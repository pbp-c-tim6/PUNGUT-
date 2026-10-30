from unittest import SkipTest, skipUnless
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.urls import reverse

from apps.activity.models import ActivityLog

try:
    from selenium import webdriver
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support import expected_conditions as EC
    from selenium.webdriver.support.ui import WebDriverWait
    HAS_SELENIUM = True
except ImportError:
    HAS_SELENIUM = False


@skipUnless(HAS_SELENIUM, "selenium is not installed (pip install selenium)")
class ActivityBrowserTests(StaticLiveServerTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        options = webdriver.EdgeOptions()
        options.add_argument("--headless=new")
        options.add_argument("--window-size=1280,900")
        try:
            cls.browser = webdriver.Edge(options=options)
        except Exception as error:
            super().tearDownClass()
            raise SkipTest(f"Edge WebDriver unavailable: {error}")

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, 'browser'):
            cls.browser.quit()
        super().tearDownClass()

    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user("kevin", password="password123")
        self.activity = ActivityLog.objects.create(
            user=self.user,
            title="Aksi Bersih Selenium",
            description="Membersihkan lingkungan dengan Selenium test",
            duration_minutes=45,
            verification_status="not_required",
        )

    def login(self, user):
        self.client.force_login(user)
        self.browser.get(self.live_server_url + "/static/style.css")
        self.browser.delete_all_cookies()
        self.browser.add_cookie({
            "name": "sessionid",
            "value": self.client.cookies["sessionid"].value,
            "path": "/",
        })

    def test_open_feed_and_detail(self):
        self.login(self.user)
        self.browser.get(self.live_server_url + reverse("apps.activity:feed"))
        WebDriverWait(self.browser, 10).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, ".activity-card"))
        )
        self.assertIn("Aksi Bersih Selenium", self.browser.page_source)

        detail_url = reverse("apps.activity:activity_detail", args=[self.activity.pk])
        self.browser.get(self.live_server_url + detail_url)
        WebDriverWait(self.browser, 10).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, ".post-card"))
        )
        self.assertIn("Aksi Bersih Selenium", self.browser.page_source)
