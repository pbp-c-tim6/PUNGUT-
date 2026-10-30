import os
from unittest import SkipTest

from django.contrib.auth import get_user_model
from django.test import LiveServerTestCase
from django.urls import reverse

try:
    from selenium import webdriver
    from selenium.webdriver.common.by import By
except ImportError:
    webdriver = None


class AccountsSeleniumTests(LiveServerTestCase):
    """Optional browser smoke tests; skipped when Selenium/Chrome is unavailable."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if os.getenv("RUN_SELENIUM_TESTS") != "1":
            raise SkipTest("Set RUN_SELENIUM_TESTS=1 to run Selenium browser tests.")
        if webdriver is None:
            raise SkipTest("selenium is not installed")
        try:
            options = webdriver.ChromeOptions()
            options.add_argument("--headless")
            options.add_argument("--no-sandbox")
            options.add_argument("--disable-dev-shm-usage")
            cls.browser = webdriver.Chrome(options=options)
        except Exception as exc:
            raise SkipTest(f"Chrome WebDriver is unavailable: {exc}") from exc

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "browser", None):
            cls.browser.quit()
        super().tearDownClass()

    def setUp(self):
        get_user_model().objects.create_user(
            username="browser-user",
            email="browser@example.com",
            password="StrongPassword123!",
        )

    def test_login_flow_renders_account_page(self):
        self.browser.get(f"{self.live_server_url}{reverse('apps.accounts:login')}")
        self.browser.find_element(By.NAME, "username").send_keys("browser-user")
        self.browser.find_element(By.NAME, "password").send_keys("StrongPassword123!")
        self.browser.find_element(By.CSS_SELECTOR, "button[type='submit']").click()
        self.assertNotIn("/login/", self.browser.current_url)
