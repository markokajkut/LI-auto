from playwright.async_api import async_playwright, Page, BrowserContext, Playwright
from playwright.async_api import TimeoutError as PlaywrightTimeoutError
from fake_useragent import UserAgent
from proxy import Proxy
from typing import List, Dict, Optional
from pathlib import Path
import asyncio
import random
import json
import os
from dotenv import load_dotenv
from settings import JSON_FILES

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

    async def start(self, use_proxies: bool = False, max_proxy_retries: int = 20, cookies_path: str = JSON_FILES / "linkedin_cookies.json"):
        """Start Playwright and launch browser, keep it persistent."""
        self.playwright = await async_playwright().start()
        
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
                # finally:
                #     print(f"All proxies failed after {max_proxy_retries} attempts.")
                #     if not self.browser.is_connected():
                #         await self.browser.close()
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

    async def login(self, cookies_path: str = JSON_FILES / "linkedin_cookies.json"):
        """Login to LinkedIn with optional proxy rotation."""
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
        if self.page.url.startswith("https://www.linkedin.com/feed/"):
            logged_in = True
        elif await self.page.is_visible('img[alt*="Profile photo"]'):
            logged_in = True

        if logged_in:
            print("Login successful!")
            cookies = await self.browser_context.cookies()
            with open(cookies_path, "w") as f:
                json.dump(cookies, f)
            return True # True on success

        # Check for potential 2FA or checkpoint
        elif await self.page.is_visible('input[name="pin"]') or "checkpoint" in self.page.url:
            print("2FA or checkpoint detected. Manual intervention may be required.")
            # await browser.close()
        else:
            print("Login may have failed...")
            await self.browser.close()

        return False  # False on failure
    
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
            "title": None,
            "about": None,
            "location": None,
            "connected": False,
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
            for key, value in profile_data.items():
                profile_data[key] = value.strip()
        except Exception:
            print("Top card info not found")

        # --- About Section ---
        try:
            about_area = self.page.locator(
                "section.artdeco-card.pv-profile-card",
            ).filter(has=self.page.locator("h2.pvs-header__title >> span.visually-hidden", has_text="About")).first
            about_area_narrow = about_area.locator("span.visually-hidden")
            
            # text_element = await about_area_narrow.nth(1).inner_text()
                        
            # about_area = self.page.locator("h2.pvs-header__title").first
            # see_more_btn = about_area.locator("button[aria-expanded='false']").first
            # if see_more_btn:
            #     await see_more_btn.click()
            #     await self.human_delay()
            # text_element = about_area.locator("span.visually-hidden").first
            profile_data["about"] = await about_area_narrow.nth(1).inner_text()
        except Exception:
            print("About section not found")

        # --- Connection / Message Button ---
        try:
            # Look for Connect button inside top_card first
            connect_btn = top_card.locator("button:has-text('Connect')").first
            if not connect_btn:
                # Sometimes Connect is in the 'More' dropdown
                more_btn = top_card.locator("button:has-text('More')").first
                if more_btn:
                    await more_btn.click()
                    await self.human_delay()
                    connect_btn = top_card.locator("button:has-text('Connect')").first

            if connect_btn:
                profile_data["connected"] = False
                await self.human_delay()
            else:
                # Already connected?
                profile_data["connected"] = True

            # Message button only appears for approved connections
            message_btn = await top_card.locator("button:has-text('Message')").first
            if message_btn and profile_data["connected"]:
                profile_data["can_message"] = True

        except Exception:
            print("Connect / Message button not found")

        return profile_data

    # # ---------- SEND CONNECTION REQUEST ----------
    # async def send_connection_request(self, message: Optional[str] = None, delay_range: tuple = (2, 6)):
    #     for url in self.profile_urls:
    #         try:
    #             print(f"Sending connection request to: {url}")
    #             await self.page.goto(url, wait_until="networkidle", timeout=60000)

    #             # Click 'Connect' button if visible
    #             if await self.page.is_visible('button:has-text("Connect")'):
    #                 await self.page.click('button:has-text("Connect")')
    #                 await asyncio.sleep(random.uniform(1, 3))

    #                 # Optional note
    #                 if message and await self.page.is_visible('button[aria-label="Add a note"]'):
    #                     await self.page.click('button[aria-label="Add a note"]')
    #                     await self.page.fill('textarea[name="message"]', message)
    #                     await asyncio.sleep(random.uniform(0.5, 2))
    #                     await self.page.click('button:has-text("Send")')
    #                 else:
    #                     # Send without note
    #                     if await self.page.is_visible('button:has-text("Send")'):
    #                         await self.page.click('button:has-text("Send")')

    #                 await asyncio.sleep(random.uniform(*delay_range))

    #         except Exception as e:
    #             print(f"Error sending connection request to {url}: {e}")
    #             continue

    # # ---------- AUTO MESSAGING SEQUENCES ----------
    # async def send_messages(self, messages: Dict[str, str], delay_range: tuple = (5, 12)):
    #     """
    #     messages: dict mapping profile URL -> message text
    #     Only works for already connected profiles
    #     """
    #     for url, message in messages.items():
    #         try:
    #             print(f"Messaging {url}")
    #             await self.page.goto(url, wait_until="networkidle", timeout=60000)
    #             if await self.page.is_visible('button:has-text("Message")'):
    #                 await self.page.click('button:has-text("Message")')
    #                 await self.page.fill('div[role="textbox"]', message)
    #                 await asyncio.sleep(random.uniform(0.5, 2))
    #                 await self.page.keyboard.press("Enter")
    #                 await asyncio.sleep(random.uniform(*delay_range))
    #         except Exception as e:
    #             print(f"Error messaging {url}: {e}")
    #             continue



def run_linkedin_login():
    linkedin_service = LinkedInService()
    asyncio.run(linkedin_service.linkedin_login())

if __name__ == "__main__":
    run_linkedin_login()