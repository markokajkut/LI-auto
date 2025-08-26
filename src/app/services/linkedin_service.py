import asyncio
import random
import json
import os
from playwright.async_api import async_playwright, Page, BrowserContext, Playwright
from playwright.async_api import TimeoutError as PlaywrightTimeoutError
from fake_useragent import UserAgent
from app.services.proxy import Proxy
from typing import List, Dict, Optional
from pathlib import Path
from dotenv import load_dotenv
from app.settings import JSON_FILES

load_dotenv()


class LinkedInService():
    def __init__(self):
        self.proxies = []
        self.email = os.getenv("LINKEDIN_EMAIL")
        self.password = os.getenv("LINKEDIN_PASSWORD")
        self.playwright: Optional[Playwright] = None
        self.browser_context: Optional[BrowserContext] = None
        self.page: Optional[Page] = None
        self.browser = None

    @staticmethod
    async def human_delay(min_sec=1, max_sec=5):
        await asyncio.sleep(random.uniform(min_sec, max_sec))

    async def start(
            self, 
            use_proxies: bool = False, 
            max_proxy_retries: int = 20, 
            cookies_path: str = JSON_FILES / "linkedin_cookies.json",
            user_agent_path: str = JSON_FILES / "linkedin_user_agent.json"
    ):
        """Start Playwright and launch browser, keep it persistent."""
        self.playwright = await async_playwright().start()
        
        # Use user agent stored in linkedin_user_agent.json
        if Path(user_agent_path).exists():
            with open(user_agent_path, "r") as f:
                user_agent = json.load(f).get("user_agent")
        # Or load a new one if none exists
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
        # Load cookies if file exists
        if Path(cookies_path).exists():
            with open(cookies_path, "r") as f:
                cookies = json.load(f)

        if use_proxies:
            self.proxies = await Proxy().load_all_proxies()
        if self.proxies:
            proxy_list = random.sample(self.proxies, k=max_proxy_retries)

            for i, proxy in enumerate(proxy_list):
                print(f"Starting browser with proxy {i+1}/{max_proxy_retries}: {proxy['server']}")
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
                                print(f"Skipping proxy {proxy['server']} due to test failure.")
                                await self.browser.close()
                                continue
                            else:
                                print(f"Proxy {proxy['server']} is working.")
                                break  # Exit loop if proxy works
                        except Exception as e:
                            print(f"Error occurred while testing proxy {proxy['server']}: {e}")
                            continue
                except Exception as e:
                    print(f"Failed to launch browser with proxy {proxy['server']}: {e}")
                    continue
            print(f"All proxies failed after {max_proxy_retries} attempts.")
            await self.browser.close()
        else:

            print("Starting session without proxy...")
            self.browser = await self.playwright.chromium.launch(headless=False, slow_mo=100)
            self.browser_context = await self.browser.new_context(**browser_context_options)
            if cookies:
                await self.browser_context.add_cookies(cookies)
            await self.browser_context.add_init_script(bot_stealth_js_script)
            self.page = await self.browser_context.new_page()

    async def test_proxy(self, page, proxy, timeout=15000):
        """Test if a proxy is working by navigating to a test site."""
        print(f"Testing proxy: {proxy['server']}")
        try:
            await page.goto("https://www.whatismyipaddress.com", wait_until="domcontentloaded", timeout=timeout)
            ip_content = await page.content()
            print(f"Proxy test successful for {proxy['server']}. Current IP (partial content): {ip_content[:200]}")
            return True
        except Exception as e:
            if "net::ERR_TUNNEL_CONNECTION_FAILED" in str(e):
                print(f"Proxy {proxy['server']} connection failed...")
            elif "Timeout" in str(e):
                print(f"Proxy {proxy['server']} request timed out...")
            else:
                print(f"Proxy test failed for {proxy['server']}: {e}")
            return False

    async def login(
            self, 
            cookies_path: str = JSON_FILES / "linkedin_cookies.json",
            user_agent_path: str = JSON_FILES / "linkedin_user_agent.json",
            login_retries: int = 3
    ) -> bool:
        """Login to LinkedIn with optional proxy rotation."""
        for attempt in range(login_retries):
            print(f"Login attempt {attempt + 1}/{login_retries}...")
            if not self.page:
                await self.start()  # make sure browser/page exists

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
                print("Clicked 'Login as' button")
            elif self.page.url.startswith("https://www.linkedin.com/feed/"):
                print("User is already logged in.")
                await self.human_delay()
            else:
                print("No 'Login as' button found, proceeding with standard login")
                await self.human_delay()
                # Fill credentials
                await self.page.fill('input[name="session_key"]', self.email)
                await self.human_delay()
                await self.page.fill('input[name="session_password"]', self.password)
                await self.human_delay()
                await self.page.click('button[type="submit"]')
                await self.human_delay()
                await self.page.wait_for_load_state("domcontentloaded", timeout=60000)

            # Robust login detection
            logged_in = False
            if self.page.url.startswith("https://www.linkedin.com/error_pages/unsupported-browser"):
                print("Unsupported browser detected.")
                # delete linkedin_user_agent.json
                if user_agent_path.exists():
                    user_agent_path.unlink()
                logged_in = False
                break
            if self.page.url.startswith("https://www.linkedin.com/feed/"):
                logged_in = True
            elif await self.page.is_visible('img[alt*="Photo of"]'):
                logged_in = True

            if logged_in:
                print("Login successful!")
                # Store cookies
                cookies = await self.browser_context.cookies()
                with open(cookies_path, "w") as f:
                    json.dump(cookies, f)
                print(f"Cookies stored at {cookies_path}")
                # Store user agent
                user_agent = await self.page.evaluate("navigator.userAgent")
                user_agent_dict = {"user_agent": user_agent}
                with open(user_agent_path, "w") as f:
                    json.dump(user_agent_dict, f)
                print(f"User agent stored at {user_agent_path}")
                return True # True on success

            # Check for potential 2FA or checkpoint
            elif await self.page.is_visible('input[name="pin"]') or "checkpoint" in self.page.url:
                print("2FA or checkpoint detected. Manual intervention may be required.")
                # await browser.close()
            else:
                print("Login may have failed...")
                await self.browser.close()

            return False  # False on failure
    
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
            print(f"Could not click element: {e}")
            return False
        
    async def goto_profile(self, profile_url: str):
        # Visit profile URL
        await self.page.goto(profile_url, wait_until="domcontentloaded")

        # Handle LinkedIn Authwall redirect
        if "linkedin.com/authwall" in self.page.url:
            print("Hit authwall, trying to bypass...")

            # Try to click "Sign in" / "Continue"
            try:
                btn = self.page.locator("button:has-text('Sign in'), a:has-text('Sign in'), button:has-text('Continue')")
                await btn.first.scroll_into_view_if_needed()
                await btn.first.click()
                await self.page.wait_for_load_state("domcontentloaded", timeout=60000)
                if self.page.url.startswith("https://www.linkedin.com/in/"):
                    print("Bypassed authwall")
                    return True
                elif "linkedin.com/authwall" in self.page.url:
                    print("Still on authwall...")
                    if await self.page.locator("h1:has-text('Join Linkedin')").count() > 0:
                        print("Detected Join Linkedin prompt.")
                        sign_in_btn = self.page.locator("button:has-text('Sign in'), a:has-text('Sign in')")
                        await sign_in_btn.first.scroll_into_view_if_needed()
                        await sign_in_btn.first.click()
                        await self.page.wait_for_load_state("domcontentloaded", timeout=60000)
                        if await self.page.locator("h1:has-text('Sign in')").count() > 0:
                            print("Detected Sign in prompt.")
                            await self.page.fill('input[name="session_key"]', self.email)
                            await self.human_delay()
                            await self.page.fill('input[name="session_password"]', self.password)
                            await self.human_delay()
                            await self.page.click('button[type="submit"]', has_text="Sign in")
                            await self.human_delay()
                            await self.page.wait_for_load_state("domcontentloaded", timeout=60000)
                            if self.page.url.startswith("https://www.linkedin.com/in/"):
                                print("Bypassed authwall")
                                return True
                    else:
                        print("Different authwall scenario...")
            except Exception as e:
                print(f"Could not bypass authwall: {e}")

        return self.page
        
    # ---------- UPLOAD PROFILE LIST ----------
    async def upload_profiles(self, profile_urls: List[str]) -> List[str]:
        """Stores profile URLs for later automation."""
        self.profile_urls = profile_urls
        return profile_urls

    # ---------- VIEW PROFILES ----------
    async def view_profiles(self, delay_range: tuple = (5, 15)):
        """Visits each profile URL with randomized delay."""
        for url in self.profile_urls:
            try:
                print(f"Visiting profile: {url}")
                await self.page.goto(url, wait_until="domcontentloaded", timeout=60000)
                await asyncio.sleep(random.uniform(*delay_range))
            except Exception as e:
                print(f"Error visiting {url}: {e}")
                continue

    async def fetch_profile_info(self, profile_url: str) -> Dict[str, Optional[str]]:
        profile_data = {
            "name": None,
            "lastname": None,
            "profile_url": profile_url,
            "title": None,
            "about": None,
            "location": None,
            "connected": False,
            "connection_pending": False,
            "can_message": False
        }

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
            print("Top card info added...")
        except Exception:
           print("Top card info not found...")

        # --- About Section ---
        try:
            about_area = self.page.locator(
                "section.artdeco-card.pv-profile-card",
            ).filter(has=self.page.locator("h2.pvs-header__title >> span.visually-hidden", has_text="About")).first
            about_area_narrow = about_area.locator("span.visually-hidden")
            profile_data["about"] = await about_area_narrow.nth(1).inner_text()
            print("About section added...")
        except Exception:
            print("About section not found...")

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
            
            print("Profile status data added...")
        except Exception:
            print("Error during profile status data extraction...")

        return profile_data

    # ---------- SEND CONNECTION REQUEST ----------
    async def send_connection_request(self, profile_url, message=None):
        profile_data = await self.fetch_profile_info(profile_url)
        if profile_data:
            print("Profile data latest info fetched")
            await self.human_delay()
            if not profile_data["connected"]:
                try:
                    print(f"Visiting profile {profile_url}...")
                    await self.goto_profile(profile_url)
                    await self.human_delay()

                    top_card = self.page.locator("section.artdeco-card").first
                    # Look for Connect button inside top_card first
                    connect_btn = top_card.locator(
                        "button[aria-label*='Invite to connect'], button:has-text('Connect')"
                    ).first
                    if await connect_btn.count() > 0:
                        await connect_btn.click()
                        print("Clicked Connect button from the top card")
                        await self.human_delay()
                        additional_note_response = await self.send_additional_note_on_conn_request(profile_data, message=message)
                        return additional_note_response
                    else:
                        # More dropdown menu text
                        more_dropdown = top_card.locator('[id*="ember"].artdeco-dropdown').first
                        # go inside aria-hidden="true" child, then into the ul > li
                        if await more_dropdown.count() > 0:
                            list_items = more_dropdown.locator('[aria-hidden="true"] ul li')
                            # get all text contents
                            texts = await list_items.all_text_contents()
                            texts = [text.strip() for text in texts]
                            if 'Connect' in texts:
                                print("Found Connect button in More dropdown")
                                # First, open the dropdown
                                more_actions_btn = self.page.locator('button[aria-label*="More actions"]').first
                                if await more_actions_btn.count() > 0:
                                    await more_actions_btn.click()
                                    await self.human_delay()
                                    # Now click "Connect"
                                    invite_to_connect = self.page.locator('div[role="button"][aria-label*="Invite to connect"]')
                                    await self.human_delay()
                                    await invite_to_connect.click()
                                    print("Clicked Connect from More actions dropdown")
                                    additional_note_response = await self.send_additional_note_on_conn_request(profile_data, message=message)
                                    return additional_note_response
                                else:
                                    print("More actions button not found")
                                    return False
                            else:
                                print("Connect button not found in More actions dropdown")
                                return False
                        else:
                            print("More dropdown not found")
                            return False
                except Exception as e:
                    print(f"Error sending connection request to {profile_url}: {e}")
                    return False
            else:
                print("Already connected, no action taken.")
                return False
        else:
            print("Profile not found or inaccessible.")
            return False

    async def enter_message_and_send(self, profile_data: dict, message: str, message_retries: int = 3):
        message_textbox = self.page.locator('div[role="textbox"][aria-label*="Write a message"]').first
        if await message_textbox.count() > 0:
            print("Found message textbox")
            await message_textbox.click()
            await self.human_delay()
            # Clean message box
            await message_textbox.type("")
            await message_textbox.press_sequentially(message, delay=50)
            await self.human_delay(5, 10)
            for attempt in range(message_retries):
                # Click Send button explicitly
                msg_submit_btn = self.page.locator('button[type="submit"][class*="send-button"]').first
                if await msg_submit_btn.count() > 0:
                    await msg_submit_btn.click()
                    print("Clicked Send button explicitly to send message")
                else:
                    # Press Enter to send
                    # Click inside to focus
                    await message_textbox.click()
                    await message_textbox.press("Control+Enter")
                    print("Pressed Ctrl+Enter to send message")
                try:
                    # wait for LinkedIn's "Message sent" toast/confirmation
                    await self.page.wait_for_selector("text=Message sent", timeout=3000)
                    print(f"Message sent to {profile_data['name']} {profile_data['lastname']}")
                    return True
                except:
                    print(f"Attempt {attempt+1} failed, retrying...")
                    await self.human_delay()
            print("Failed to send message after retries.")
            return False

    async def send_additional_note_on_conn_request(self, profile_data, message: str = None):
        try:
            modal_window = self.page.locator('div[role="dialog"][aria-labelledby*="send-invite-modal"]').first
            if await modal_window.count() > 0:
                print("Found connection request modal")
                if message:
                    add_note_btn = modal_window.locator('button[aria-label*="Add note"]').first
                    if await add_note_btn.count() > 0:
                        await self.human_delay()
                        text_area = modal_window.locator('textarea[name="message"][id="custom-message"]').first
                        if await text_area.count() > 0:
                            if len(message) <= 300:
                                # Click to focus
                                await text_area.click()
                                # Fill or type the message
                                await text_area.fill(message)
                                await self.human_delay()
                                send_btn = modal_window.locator('button[aria-label*="Send"]').first
                                if await send_btn.count() > 0:
                                    await send_btn.click()
                                    print(f"Sent additional note to {profile_data['name']} {profile_data['lastname']}")
                                    return True
                                else:
                                    print("Send button not found in modal")
                                    return False
                            else:
                                print("Message is too long, not sending. Needs to be 300 characters or less.")
                                return False    
                        else:
                            print("Text area not found in modal")
                            return False
                    else:
                        print("Add note button not found in modal")
                        return False
                else:
                    send_without_note_btn = modal_window.locator('button[aria-label*="Send without a note"]').first
                    if await send_without_note_btn.count() > 0:
                        await send_without_note_btn.click()
                        print(f"Sent connection request to {profile_data['name']} {profile_data['lastname']} without note")
                        return True
                    else:
                        print("Send without note button not found in modal")
                        return False
            else:
                print("Connection request 'additional notes' modal not found")
                return False
        except Exception as e:
            print(f"Error occurred while sending additional note: {e}")
            return False
        

    async def send_initial_message(self, profile_url, message: str):
        """
        Send an initial message to a profile.
        Only works for already connected profiles
        """
        profile_data = await self.fetch_profile_info(profile_url)
        if profile_data:
            print("Profile data latest info fetched")
            await self.human_delay()
            if profile_data["connected"] and profile_data["can_message"]:
                try:
                    print(f"Visiting profile {profile_url}...")
                    await self.goto_profile(profile_url)
                    await self.human_delay()

                    top_card = self.page.locator("section.artdeco-card").first
                    # Look for Message button inside top_card
                    message_btn = top_card.locator(
                        "button:has-text('Message'), button[aria-label*='Message']"
                    ).first
                    if await message_btn.count() > 0:
                        await message_btn.click()
                        print("Clicked Message button from the top card")
                        await self.human_delay()
                        msg_status = await self.enter_message_and_send(profile_data, message)
                        return msg_status
                    else:
                        print("Message button not found in top card")
                        print("Attempting to find message button in the 'More' dropdown...")
                        # More dropdown menu text
                        more_dropdown = top_card.locator('[id*="ember"].artdeco-dropdown').first
                        # go inside aria-hidden="true" child, then into the ul > li
                        if await more_dropdown.count() > 0:
                            list_items = more_dropdown.locator('[aria-hidden="true"] ul li')
                            # get all text contents
                            texts = await list_items.all_text_contents()
                            texts = [text.strip() for text in texts]
                            if 'Message' in texts:
                                print("Found Message button in More dropdown")
                                # First, open the dropdown
                                more_actions_btn = self.page.locator('button[aria-label*="More actions"]').first
                                if await more_actions_btn.count() > 0:
                                    await more_actions_btn.click()
                                    await self.human_delay()
                                    # Now click "Message"
                                    invite_to_connect = self.page.locator('div[role="button"][aria-label*="Message"]')
                                    await self.human_delay()
                                    await invite_to_connect.click()
                                    print("Clicked Message from More actions dropdown")
                                    await self.human_delay()
                                    msg_status = await self.enter_message_and_send(profile_data, message)
                                    return msg_status
                                else:
                                    print("Message button not found in More dropdown")
                                    return False
                            else:
                                print("Message string not found in More dropdown list of strings")
                                return False
                        else:
                            print("More dropdown not found")
                            return False
                except Exception as e:
                    print(f"Error messaging {profile_url}: {e}")
            else:
                print("Not connected or cannot message, no action taken.")
        else:
            print("Profile not found or inaccessible.")