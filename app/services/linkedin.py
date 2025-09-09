import asyncio
import random
import json
from typing import Any
from playwright.async_api import async_playwright, Page, BrowserContext, Playwright
from playwright.async_api import TimeoutError as PlaywrightTimeoutError
from fake_useragent import UserAgent
from app.services.proxy import Proxy
from typing import Optional
from app import crud
from app.database import AsyncSessionLocal
from app.redis import get_redis
from app.settings import FERNET, COOKIES_EXPIRATION_TIME, logger


class LinkedInService():
    def __init__(self, email: str, password: str):
        self.proxies = []
        self.email = email
        self.password = password
        self.playwright: Optional[Playwright] = None
        self.browser_context: Optional[BrowserContext] = None
        self.page: Optional[Page] = None
        self.browser = None
        #self.redis_client = get_redis()

    @staticmethod
    async def human_delay(min_sec=1, max_sec=5):
        await asyncio.sleep(random.uniform(min_sec, max_sec))
        
    async def is_alive(self) -> bool:
        try:
            if not self.page or not self.browser:
                return False
            return not self.page.is_closed() and self.browser.is_connected()
        except Exception:
            return False
        
    async def close(self) -> bool:
        try:
            if await self.is_alive(): #and self.browser.is_connected():
                await self.browser.close()
                return True
            return False
        except Exception:
            return False


    async def start(
            self, 
            use_proxies: bool = False, 
            max_proxy_retries: int = 20
    ):
        """Start Playwright and launch browser, keep it persistent."""
        self.playwright = await async_playwright().start()

        # Initialize Redis
        self.redis_client = await get_redis()

        # Use user agent stored in Redis
        user_agent_key = f"user_agent:{self.email}"
        user_agent_data = await self.redis_client.get(user_agent_key)
        if user_agent_data:
            user_agent = json.loads(user_agent_data).get("user_agent")
        else:
            ua = UserAgent()
            user_agent = ua.random
            # Retry until we get a desktop user agent
            while any(x in user_agent.lower() for x in ["mobile", "iphone", "ipad", "android"]):
                user_agent = ua.random

        # Configure browser context
        browser_context_options = {
            "user_agent": user_agent,
            #"viewport": {"width": 1280, "height": 720},
            "viewport": None,
            "extra_http_headers": {"Accept-Language": "en-US,en;q=0.9"}
        }

        # Disable WebRTC / bot detection
        bot_stealth_js_script = """
            Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
            Object.defineProperty(navigator, 'platform', {get: () => 'Win32'});
            Object.defineProperty(window, 'RTCPeerConnection', {value: undefined});
            Object.defineProperty(window, 'webkitRTCPeerConnection', {value: undefined});
            Object.defineProperty(window, 'mozRTCPeerConnection', {value: undefined});
            Object.defineProperty(navigator, 'getUserMedia', {value: undefined});
            Object.defineProperty(navigator, 'webkitGetUserMedia', {value: undefined});
            Object.defineProperty(navigator, 'mozGetUserMedia', {value: undefined});
        """

        cookies = None
        # Load cookies from Redis
        cookies_key = f"cookies:{self.email}"
        cookies_data = await self.redis_client.get(cookies_key)
        if cookies_data:
            cookies = json.loads(FERNET.decrypt(cookies_data).decode())

        if use_proxies:
            self.proxies = await Proxy().load_all_proxies()
        if self.proxies:
            proxy_list = random.sample(self.proxies, k=max_proxy_retries)

            for i, proxy in enumerate(proxy_list):
                logger.info(f"Starting browser with proxy {i+1}/{max_proxy_retries}: {proxy['server']}")
                browser_context_options["proxy"] = proxy
                try:
                    self.browser = await self.playwright.chromium.launch(headless=False, slow_mo=100, args=["--start-maximized"])
                    self.browser_context = await self.browser.new_context(**browser_context_options)
                    if cookies:
                        await self.browser_context.add_cookies(cookies)
                    await self.browser_context.add_init_script(bot_stealth_js_script)
                    self.page = await self.browser_context.new_page()
                    if proxy:
                        try:
                            # Test proxy if applicable
                            if not await self.test_proxy(self.page, proxy, timeout=30000):
                                logger.warning(f"Skipping proxy {proxy['server']} due to test failure.")
                                await self.browser.close()
                                continue
                            else:
                                logger.warning(f"Proxy {proxy['server']} is working.")
                                break  # Exit loop if proxy works
                        except Exception as e:
                            logger.error(f"Error occurred while testing proxy {proxy['server']}: {e}")
                            continue
                except Exception as e:
                    logger.error(f"Failed to launch browser with proxy {proxy['server']}: {e}")
                    continue
            logger.error(f"All proxies failed after {max_proxy_retries} attempts.")
            await self.browser.close()
        else:
            logger.info("Starting session without proxy...")
            #self.browser = await self.playwright.chromium.launch(headless=False, slow_mo=100) # FOR LOCAL DEVELOPMENT, UI VISIBLE
            self.browser = await self.playwright.chromium.launch(
                headless=True, 
                args=["--no-sandbox", "--disable-setuid-sandbox"]
            )
            self.browser_context = await self.browser.new_context(**browser_context_options)
            if cookies:
                await self.browser_context.add_cookies(cookies)
            await self.browser_context.add_init_script(bot_stealth_js_script)
            self.page = await self.browser_context.new_page()
        await self.redis_client.close()

    async def test_proxy(self, page, proxy, timeout=15000):
        """Test if a proxy is working by navigating to a test site."""
        logger.info(f"Testing proxy: {proxy['server']}")
        try:
            await page.goto("https://www.whatismyipaddress.com", wait_until="domcontentloaded", timeout=timeout)
            ip_content = await page.content()
            logger.info(f"Proxy test successful for {proxy['server']}. Current IP (partial content): {ip_content[:200]}")
            return True
        except Exception as e:
            if "net::ERR_TUNNEL_CONNECTION_FAILED" in str(e):
                logger.warning(f"Proxy {proxy['server']} connection failed...")
            elif "Timeout" in str(e):
                logger.warning(f"Proxy {proxy['server']} request timed out...")
            else:
                logger.warning(f"Proxy test failed for {proxy['server']}: {e}")
            return False

    async def get_session_data(self, outreach_profile_id: int) -> tuple:
        cookies_key = f"cookies:{self.email}"
        user_agent_key = f"user_agent:{self.email}"

        cookies = await self.redis_client.get(cookies_key)
        user_agent = await self.redis_client.get(user_agent_key)

        if cookies and user_agent:
            return (
                json.loads(FERNET.decrypt(cookies).decode()),
                json.loads(user_agent).get("user_agent")
            )

        # Redis miss → check DB
        async with AsyncSessionLocal() as db:
            session = await crud.get_linkedin_session(db, outreach_profile_id)
        if session and session.cookies and session.user_agent:
            cookies = json.loads(FERNET.decrypt(session.cookies.encode()).decode())
            user_agent = session.user_agent

            # repopulate Redis for faster next login
            await self.redis_client.setex(cookies_key, COOKIES_EXPIRATION_TIME, session.cookies.encode())
            await self.redis_client.setex(user_agent_key, COOKIES_EXPIRATION_TIME, json.dumps({"user_agent": user_agent}))
            return cookies, user_agent

        return None, None

    async def login(self, outreach_profile_id: int) -> bool:
        """Login to LinkedIn with optional proxy rotation."""
        if not await self.is_alive():
            await self.start()  # make sure browser/page exists

        cookies_key = f"cookies:{self.email}"
        user_agent_key = f"user_agent:{self.email}"

        # --- Step 1: Try to restore session from Redis/DB ---
        cookies, user_agent = await self.get_session_data(outreach_profile_id)
        if cookies and user_agent:
            logger.info(f"Found stored session for {self.email}, trying to restore...")
            # Set user agent
            self.browser_context = await self.browser.new_context(user_agent=user_agent)
            self.page = await self.browser_context.new_page()

            # Set cookies
            await self.browser_context.add_cookies(cookies)

            # Try direct navigation to feed
            await self.page.goto("https://www.linkedin.com/feed/", wait_until="domcontentloaded", timeout=60000)
            await self.human_delay()

            if self.page.url.startswith("https://www.linkedin.com/feed/"):
                logger.info("Restored session successfully via cookies.")
                return True
            else:
                logger.warning("Stored session invalid, falling back to normal login...")

        # --- Step 2: Do normal login with credentials ---
        # Navigate to LinkedIn login page first
        await self.page.goto("https://www.linkedin.com/login", wait_until="domcontentloaded", timeout=60000)
        await self.human_delay()

        # Handle welcome back screen
        # Check if "Login as ..." button exists
        login_as_button = self.page.locator('button[aria-label^="Login as"]')
        if await login_as_button.count() > 0:
            # Click it
            await login_as_button.first.click()
            await self.human_delay()
            logger.info("Clicked 'Login as' button")
        elif self.page.url.startswith("https://www.linkedin.com/feed/"):
            logger.info("User is already logged in.")
            await self.human_delay()
        else:
            logger.info("No 'Login as' button found, proceeding with standard login")
            await self.human_delay()
            # Fill credentials
            await self.page.fill('input[name="session_key"]', self.email)
            await self.human_delay()
            await self.page.fill('input[name="session_password"]', self.password)
            await self.human_delay()
            await self.page.click('button[type="submit"]')
            await self.human_delay()
            await self.page.wait_for_load_state("domcontentloaded", timeout=60000)

        # --- Step 3: Detect login success/failure ---
        # Robust login detection
        logged_in = False
        if self.page.url.startswith("https://www.linkedin.com/error_pages/unsupported-browser"):
            logger.warning("Unsupported browser detected.")
            # Delete user agent from Redis
            await self.redis_client.delete(user_agent_key)
            logged_in = False
            return False
        if self.page.url.startswith("https://www.linkedin.com/feed/"):
            logged_in = True
        elif await self.page.is_visible('img[alt*="Photo of"]'):
            logged_in = True

        if logged_in:
            logger.info("Login successful!")
            
            # --- Step 4: Store cookies and user agent ---
            cookies = await self.browser_context.cookies()
            encrypted_cookies = FERNET.encrypt(json.dumps(cookies).encode())
            user_agent = await self.page.evaluate("navigator.userAgent")
            user_agent_dict = {"user_agent": user_agent}

            # Save to Redis
            await self.redis_client.setex(cookies_key, COOKIES_EXPIRATION_TIME, encrypted_cookies)  # 1 year TTL
            await self.redis_client.setex(user_agent_key, COOKIES_EXPIRATION_TIME, json.dumps(user_agent_dict))  # 1 year TTL
            logger.info(f"Stored session in Redis for {self.email}")

            async with AsyncSessionLocal() as db:
                # Save to DB
                await crud.save_linkedin_session(
                    db=db,
                    outreach_profile_id=outreach_profile_id,
                    cookies=json.dumps(cookies),
                    user_agent=user_agent,
                )
                logger.info(f"Stored session in DB for {self.email}")
            return True

        # --- Step 5: Handle 2FA / checkpoint ---
        elif await self.page.is_visible('input[name="pin"]') or "checkpoint" in self.page.url:
            logger.warning("2FA or checkpoint detected. Manual intervention may be required.")
            # Here the 2captcha logic will be added
            return False
        else:
            logger.error("Login failed, clearing state session...")
            await self.redis_client.delete(user_agent_key)
            await self.redis_client.delete(cookies_key)
            return False
        
    
    #async def check_if_linkedin_url_is_valid(self):


    async def get_user_linkedin_url(self):
        # Locate the <img> element
        img = self.page.locator('img[alt*="Photo of"]').first  

        # Go to its parent <a>
        parent_a = img.locator("xpath=..")

        # Get the href attribute
        href = await parent_a.get_attribute("href")

        return f"https://www.linkedin.com{href}"


    async def click_if_visible(locator, timeout: int = 15000) -> bool:
        """
        Tries to click a locator if it exists and is visible.
        Returns True if clicked, False otherwise.
        """
        try:
            if await locator.count() == 0:
                return False  # element not found

            await locator.scroll_into_view_if_needed()
            await locator.wait_for(state="visible", timeout=timeout)
            await locator.click()
            return True

        except PlaywrightTimeoutError:
            # element exists but never became visible in time
            return False
        except Exception as e:
            # catch-all for weird cases (e.g. detached node)
            logger.warning(f"Could not click element: {e}")
            return False
        
    async def goto_profile(self, profile_url: str):
        # Visit profile URL
        await self.page.goto(profile_url, wait_until="domcontentloaded")

        # Handle LinkedIn Authwall redirect
        if "linkedin.com/authwall" in self.page.url:
            logger.warning("Hit authwall, trying to bypass...")

            # Try to click "Sign in" / "Continue"
            try:
                btn = self.page.locator("button:has-text('Sign in'), a:has-text('Sign in'), button:has-text('Continue')")
                await btn.first.scroll_into_view_if_needed()
                await btn.first.click()
                await self.page.wait_for_load_state("domcontentloaded", timeout=60000)
                if self.page.url.startswith("https://www.linkedin.com/in/"):
                    logger.info("Bypassed authwall")
                    return True
                elif "linkedin.com/authwall" in self.page.url:
                    logger.warning("Still on authwall...")
                    if await self.page.locator("h1:has-text('Join Linkedin')").count() > 0:
                        logger.info("Detected Join Linkedin prompt.")
                        sign_in_btn = self.page.locator("button:has-text('Sign in'), a:has-text('Sign in')")
                        await sign_in_btn.first.scroll_into_view_if_needed()
                        await sign_in_btn.first.click()
                        await self.page.wait_for_load_state("domcontentloaded", timeout=60000)
                        if await self.page.locator("h1:has-text('Sign in')").count() > 0:
                            logger.info("Detected Sign in prompt.")
                            await self.page.fill('input[name="session_key"]', self.email)
                            await self.human_delay()
                            await self.page.fill('input[name="session_password"]', self.password)
                            await self.human_delay()
                            await self.page.click('button[type="submit"]', has_text="Sign in")
                            await self.human_delay()
                            await self.page.wait_for_load_state("domcontentloaded", timeout=60000)
                            if self.page.url.startswith("https://www.linkedin.com/in/"):
                                logger.info("Bypassed authwall")
                                return True
                    else:
                        logger.warning("Different authwall scenario...")
            except Exception as e:
                logger.error(f"Could not bypass authwall: {e}")

        return self.page
        

    async def fetch_profile_info(self, profile_url: str) -> dict[str, Any] | None:
        # profile_data = {
        #     "name": None,
        #     "lastname": None,
        #     "profile_url": profile_url,
        #     "title": None,
        #     "about": None,
        #     "location": None,
        #     "connected": False,
        #     "connection_pending": False,
        #     "can_message": False
        # }
        profile_data = {}

        await self.goto_profile(profile_url)
        await self.human_delay()

        # --- Top card: Name, Lastname, Title, Location ---
        try:
            top_card = self.page.locator("section.artdeco-card").first
            profile_data["name"] = await top_card.locator("h1").text_content()
            if profile_data["name"]:
                name_parts = profile_data["name"].strip().split()
                profile_data["name"] = name_parts[0]
                profile_data["lastname"] = " ".join(name_parts[1:])
            profile_data["title"] = await top_card.locator("div.text-body-medium").text_content()
            profile_data["location"] = await top_card.locator("span.text-body-small.inline.t-black--light.break-words").text_content()
            
            profile_data["title"] = profile_data["title"].strip() if profile_data["title"] else None
            profile_data["location"] = profile_data["location"].strip() if profile_data["location"] else None
            logger.info("Top card info added...")
        except Exception:
            logger.warning("Top card info not found...")

        # --- About Section ---
        try:
            about_area = self.page.locator(
                "section.artdeco-card.pv-profile-card",
            ).filter(has=self.page.locator("h2.pvs-header__title >> span.visually-hidden", has_text="About")).first
            about_area_narrow = about_area.locator("span.visually-hidden")
            profile_data["about"] = await about_area_narrow.nth(1).inner_text()
            logger.info("About section added...")
        except Exception:
            logger.warning("About section not found...")

        # --- Connection / Message / Pending Buttons ---
        try:
            # Look for Connect button inside top_card first
            connect_btn = top_card.locator(
                "button[aria-label*='Invite to connect'], button:has-text('Connect')"
            ).first

            # Look for Message button inside top_card
            message_btn = top_card.locator(
                "button:has-text('Message'), button[aria-label*='Message']"
            ).first

            # Look for Pending button inside top_card
            pending_btn = top_card.locator(
                "button:has-text('Pending'), button[aria-label*='Pending']"
            ).first

            # More dropdown menu text
            more_dropdown = top_card.locator('[id*="ember"].artdeco-dropdown').first
            # go inside aria-hidden="true" child, then into the ul > li
            if await more_dropdown.count() > 0:
                list_items = more_dropdown.locator('[aria-hidden="true"] ul li')
                # get all text contents
                texts = await list_items.all_text_contents()
                texts = [text.strip() for text in texts]

            if texts:
                for text in texts:
                    if 'Remove Connection' in text:
                        profile_data["connected"] = True
                        profile_data["can_message"] = True
                        break
                    if 'Pending' in text:
                        profile_data["connection_pending"] = True
                        profile_data["connected"] = False
                        profile_data["can_message"] = False
                        break
                    if 'Connect' in text:
                        profile_data["connected"] = False
                        profile_data["can_message"] = False

            if await connect_btn.count() > 0:
                profile_data["connected"] = False
                profile_data["can_message"] = False
            if await pending_btn.count() > 0:
                profile_data["connection_pending"] = True
                profile_data["connected"] = False
                profile_data["can_message"] = False

            logger.info("Profile status data added...")
        except Exception:
            logger.error("Error during profile status data extraction...")

        return profile_data

    # ---------- SEND CONNECTION REQUEST ----------
    async def send_connection_request(self, profile_url, message=None) -> bool:
        try:
            logger.info(f"Visiting profile {profile_url}...")
            await self.goto_profile(profile_url)
            await self.human_delay()

            main_part = self.page.locator("main").first
            if await main_part.count() == 0:
                return False

            top_card = main_part.locator("section.artdeco-card").first
            if await top_card.count() == 0:
                return False
            
            # Look for Connect button inside top_card first
            connect_btn = top_card.locator(
                "button[aria-label*='Invite to connect'], button:has-text('Connect')"
            ).first
            if await connect_btn.count() > 0:
                await connect_btn.click()
                logger.info("Clicked Connect button from the top card")
                await self.human_delay()
                send_without_note_response = await self.handle_send_without_note_modal(profile_url)
                return send_without_note_response
            else:
                # More dropdown menu text
                more_dropdown = top_card.locator('[id*="ember"].artdeco-dropdown').first
                # go inside aria-hidden="true" child, then into the ul > li
                if await more_dropdown.count() == 0:
                    logger.error("More dropdown not found")
                    return False
                list_items = more_dropdown.locator('[aria-hidden="true"] ul li')
                # get all text contents
                texts = await list_items.all_text_contents()
                texts = [text.strip() for text in texts]
                if 'Connect' not in texts:
                    logger.error("Connect button not found in More actions dropdown")
                    return False
                logger.info("Found Connect button in More dropdown")
                # First, open the dropdown
                more_actions_btn = main_part.locator('button[aria-label*="More actions"]').first
                if await more_actions_btn.count() == 0:
                    logger.warning("More actions button not found")
                    return False
                await more_actions_btn.click()
                await self.human_delay()
                # Now click "Connect"
                invite_to_connect = main_part.locator('div[role="button"][aria-label^="Invite"][aria-label$="to connect"]').first
                if await invite_to_connect.count() == 0:
                    logger.warning("Connect button not found in More actions dropdown")
                    return False
                await self.human_delay()
                await invite_to_connect.click()
                logger.info("Clicked Connect from More actions dropdown")
                send_without_note_response = await self.handle_send_without_note_modal(profile_url)
                return send_without_note_response
        except Exception as e:
            logger.error(f"Error sending connection request to {profile_url}: {e}")
            return False


    async def enter_message_and_send(self, profile_url: str, message: str, message_retries: int = 3) -> bool:
        message_textbox = self.page.locator('div[role="textbox"][aria-label*="Write a message"]').first
        if await message_textbox.count() == 0:
            logger.error("Couldn't find message textbox")
            return False
        await message_textbox.click()
        await self.human_delay()
        # Clean message box
        await message_textbox.type("")
        await message_textbox.press_sequentially(message, delay=50)
        await self.human_delay(5, 10)
        for attempt in range(message_retries):
            # Click Send button explicitly
            msg_submit_btn = self.page.locator('button[type="submit"][class*="send-button"]').first
            if await msg_submit_btn.count() == 0:
                logger.warning("Couldn't find message submit button")
                # Press Enter to send
                # Click inside to focus
                await message_textbox.click()
                await message_textbox.press("Control+Enter")
                logger.info("Pressed Ctrl+Enter to send message")
            else:
                await msg_submit_btn.click()
                logger.info("Clicked Send button explicitly to send message")
                    
            try:
                # wait for LinkedIn's "Message sent" toast/confirmation
                await self.page.wait_for_selector("text=Message sent", timeout=3000)
                logger.info(f"Message sent to {profile_url}")
                return True
            except:
                logger.warning(f"Attempt {attempt+1} failed, retrying...")
                await self.human_delay()
        logger.error(f"Failed to send message after {message_retries} retries.")
        return False

    async def handle_send_without_note_modal(self, profile_url: str) -> bool:
        try:
            modal_window = self.page.locator('div[role="dialog"][aria-labelledby*="send-invite-modal"]').first
            if await modal_window.count() == 0:
                return False
            logger.info("Found connection request modal")
            send_without_note_btn = modal_window.locator('button[aria-label*="Send without a note"]').first
            if await send_without_note_btn.count() == 0:
                logger.warning("Send without note button not found in modal")
                return False
            await send_without_note_btn.click()
            logger.info(f"Sent connection request to {profile_url}")
            return True
        except Exception as e:
            logger.error(f"Error occurred while handling 'send without note' modal: {e}")
            return False


    async def send_additional_note_on_conn_request(self, profile_url, message: str = None):
        try:
            modal_window = self.page.locator('div[role="dialog"][aria-labelledby*="send-invite-modal"]').first
            if await modal_window.count() > 0:
                logger.info("Found connection request modal")
                if message:
                    logger.info("message")
                    add_note_btn = modal_window.locator('button[aria-label*="Add a free note"]').first
                    if await add_note_btn.count() > 0:
                        logger.info("add note btn count")
                        await self.human_delay()
                        await add_note_btn.click()
                        text_area = modal_window.locator('textarea[name="message"][id="custom-message"]').first
                        if await text_area.count() > 0:
                            logger.info("text area count")
                            if len(message) <= 300:
                                logger.info("len message")
                                # Click to focus
                                await text_area.click()
                                await self.human_delay()
                                # Fill or type the message
                                await text_area.fill(message)
                                await self.human_delay()
                                send_btn = modal_window.locator('button[aria-label*="Send"]').first
                                if await send_btn.count() > 0:
                                    logger.info("send btn count")
                                    await send_btn.click()
                                    logger.info(f"Sent additional note to {profile_url}")
                                    return True
                                else:
                                    logger.warning("Send button not found in modal")
                                    return False
                            else:
                                logger.warning("Message is too long, not sending. Needs to be 300 characters or less.")
                                return False
                        else:
                            logger.warning("Text area not found in modal")
                            return False
                    else:
                        logger.warning("Add note button not found in modal")
                        return False
                else:
                    send_without_note_btn = modal_window.locator('button[aria-label*="Send without a note"]').first
                    if await send_without_note_btn.count() > 0:
                        await send_without_note_btn.click()
                        logger.info(f"Sent connection request to {profile_url}")
                        return True
                    else:
                        logger.warning("Send without note button not found in modal")
                        return False
            else:
                logger.warning("Connection request 'additional notes' modal not found")
                return False
        except Exception as e:
            logger.error(f"Error occurred while sending additional note: {e}")
            return False
        

    async def send_message(self, profile_url: str, message: str) -> bool:
        """
        Send a message to a profile.
        Only works for already connected profiles
        """
        try:
            logger.info(f"Visiting profile {profile_url}...")
            await self.goto_profile(profile_url)
            await self.human_delay()
            top_card = self.page.locator("section.artdeco-card").first
            if await top_card.count() == 0:
                logger.error("Top card not found...")
                return False
            # Look for Message button inside top_card
            message_btn = top_card.locator(
                "button:has-text('Message'), button[aria-label*='Message']"
            ).first
            if await message_btn.count() == 0:
                logger.warning("Message button not found in the top card")
                logger.info("Attempting to find message button in the 'More' dropdown...")
                # More dropdown menu text
                more_dropdown = top_card.locator('[id*="ember"].artdeco-dropdown').first
                # go inside aria-hidden="true" child, then into the ul > li
                if await more_dropdown.count() == 0:
                    logger.error("More dropdown not found")
                    return False
                list_items = more_dropdown.locator('[aria-hidden="true"] ul li')
                # get all text contents
                texts = await list_items.all_text_contents()
                texts = [text.strip() for text in texts]
                if 'Message' not in texts:
                    logger.error("Message button not found in More dropdown")
                    return False
                logger.info("Found Message button in More dropdown")
                # First, open the dropdown
                more_actions_btn = self.page.locator('button[aria-label*="More actions"]').first
                if await more_actions_btn.count() == 0:
                    logger.error("More actions button not found")
                    return False
                await more_actions_btn.click()
                await self.human_delay()
                # Now click "Message"
                message_btn = self.page.locator('div[role="button"][aria-label*="Message"]').first
                if await message_btn.count() == 0:
                    logger.error("Message button not found in More dropdown")
                    return False
                await message_btn.click()
                logger.info("Clicked Message from More actions dropdown")
                await self.human_delay()
                msg_status = await self.enter_message_and_send(profile_url, message)
                return msg_status
            await message_btn.click()
            logger.info("Clicked Message button from the top card")
            await self.human_delay()
            msg_status = await self.enter_message_and_send(profile_url, message)
            return msg_status
        except Exception as e:
            logger.error(f"Error messaging {profile_url}: {e}")
            return False