from selenium import webdriver
from fake_useragent import UserAgent
from selenium_stealth import stealth

# Generate a random User-Agent
user_agent = UserAgent().random

# create ChromeOptions object
options = webdriver.ChromeOptions()
options.add_argument('--headless')
options.add_argument(f"user-agent={user_agent}")

# Set up WebDriver
driver = webdriver.Chrome(options=options)



# Open a webpage
#driver.get("https://opensea.io/")
driver.get("https://www.whatismybrowser.com/")
print(f"Using User-Agent: {user_agent}")
print(driver.title)



driver.quit()