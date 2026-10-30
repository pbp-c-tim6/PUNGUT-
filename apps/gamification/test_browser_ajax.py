"""Functional tests: module 5 AJAX actions in a real (headless Edge) browser.

Skipped automatically when selenium or Edge is not available.
"""
from datetime import timedelta
from decimal import Decimal
from unittest import SkipTest, skipUnless

from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Follow
from apps.activity.models import ActivityLog
from apps.events.models import Event, LocationReport

from .models import Notification

try:
    from selenium import webdriver
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support import expected_conditions as EC
    from selenium.webdriver.support.ui import WebDriverWait
    HAS_SELENIUM = True
except ImportError:
    HAS_SELENIUM = False


@skipUnless(HAS_SELENIUM, "selenium is not installed (pip install selenium)")
class AjaxBrowserTests(StaticLiveServerTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        options = webdriver.EdgeOptions()
        options.add_argument("--headless=new")
        options.add_argument("--window-size=1280,900")
        try:
            cls.browser = webdriver.Edge(options=options)
        except Exception as error:  # no Edge/driver on this machine
            super().tearDownClass()
            raise SkipTest(f"Edge WebDriver unavailable: {error}")

    @classmethod
    def tearDownClass(cls):
        cls.browser.quit()
        super().tearDownClass()

    def setUp(self):
        User = get_user_model()
        self.staff = User.objects.create_user("mod", password="x", is_staff=True)
        self.ana = User.objects.create_user("ana", password="x", display_name="Ana")

    def login(self, user):
        self.client.force_login(user)
        self.browser.get(self.live_server_url + "/static/gamification/js/ajax-actions.js")
        self.browser.delete_all_cookies()
        self.browser.add_cookie({"name": "sessionid", "value": self.client.cookies["sessionid"].value, "path": "/"})

    def open(self, url):
        self.browser.get(self.live_server_url + url)
        self.browser.execute_script("window.__noReload = true;")

    def wait(self, condition, timeout=8):
        return WebDriverWait(self.browser, timeout).until(condition)

    def assertNoReload(self):
        self.assertTrue(self.browser.execute_script("return window.__noReload === true;"))

    def toast_text(self):
        return self.wait(EC.visibility_of_element_located((By.CSS_SELECTOR, ".lb-toast"))).text

    def test_moderation_verify_without_reload(self):
        report = LocationReport.objects.create(
            reporter=self.ana, cleanup_status="cleaned", collected_weight_kg=Decimal("3"), verification_status="pending",
        )
        self.login(self.staff)
        self.open(reverse("apps.gamification:admin_moderation"))
        kg = self.browser.find_element(By.ID, f"kg-{report.pk}")
        kg.clear()
        kg.send_keys("6.25")
        self.browser.find_element(By.CSS_SELECTOR, f"#lp-{report.pk} .ad-verify-form button").click()
        self.assertIn(f"LP-{report.pk} diverifikasi", self.toast_text())
        self.wait(EC.invisibility_of_element_located((By.ID, f"lp-{report.pk}")))
        self.assertEqual(self.browser.find_element(By.CSS_SELECTOR, '[data-count="pending"]').text, "0")
        self.assertIn("Tidak ada laporan", self.browser.find_element(By.CSS_SELECTOR, ".ad-mod-list").text)
        self.assertNoReload()
        report.refresh_from_db()
        self.assertEqual((report.verification_status, report.collected_weight_kg), ("verified", Decimal("6.25")))

    def test_moderation_invalid_weight_shows_error(self):
        report = LocationReport.objects.create(
            reporter=self.ana, cleanup_status="cleaned", collected_weight_kg=Decimal("3"), verification_status="pending",
        )
        self.login(self.staff)
        self.open(reverse("apps.gamification:admin_moderation"))
        self.browser.execute_script(f"document.getElementById('kg-{report.pk}').removeAttribute('min');")
        kg = self.browser.find_element(By.ID, f"kg-{report.pk}")
        kg.clear()
        kg.send_keys("-2")
        self.browser.find_element(By.CSS_SELECTOR, f"#lp-{report.pk} .ad-verify-form button").click()
        self.assertEqual(self.toast_text(), "Berat minimal 0.01 kg.")
        self.assertTrue(self.browser.find_element(By.ID, f"lp-{report.pk}").is_displayed())
        self.assertNoReload()

    def test_notifications_mark_all_without_reload(self):
        Notification.objects.create(recipient=self.ana, title="Halo")
        self.login(self.ana)
        self.open(reverse("apps.gamification:notifications"))
        self.assertTrue(self.browser.find_elements(By.CSS_SELECTOR, ".nav-bell-count"))
        self.browser.find_element(By.CSS_SELECTOR, ".nt-mark-all").click()
        self.assertIn("ditandai dibaca", self.toast_text())
        self.wait(lambda b: not b.find_elements(By.CSS_SELECTOR, ".nt-item.is-unread"))
        self.assertFalse(self.browser.find_elements(By.CSS_SELECTOR, ".nav-bell-count"))
        self.assertFalse(self.browser.find_elements(By.CSS_SELECTOR, ".nt-mark-all"))
        self.assertNoReload()

    def test_ban_toggle_swaps_row(self):
        self.login(self.staff)
        self.open(reverse("apps.gamification:admin_users"))
        row_button = self.browser.find_element(By.XPATH, "//tr[.//text()[contains(., '@ana')]]//button")
        self.assertEqual(row_button.text, "Ban")
        row_button.click()
        self.assertIn("diblokir", self.toast_text())
        self.wait(lambda b: b.find_element(By.XPATH, "//tr[.//text()[contains(., '@ana')]]//button").text == "Unban")
        self.assertEqual(self.browser.find_element(By.CSS_SELECTOR, '[data-count="banned"]').text, "1")
        self.assertNoReload()

    def test_content_delete_with_confirm(self):
        activity = ActivityLog.objects.create(user=self.ana, title="Promo judi", duration_minutes=5)
        self.login(self.staff)
        self.open(reverse("apps.gamification:admin_content"))
        self.browser.find_element(By.CSS_SELECTOR, ".ad-content-action button").click()
        self.wait(EC.alert_is_present()).accept()
        self.assertIn("dihapus", self.toast_text())
        self.wait(lambda b: "Promo judi" not in b.find_element(By.CSS_SELECTOR, "tbody").text)
        self.assertEqual(self.browser.find_element(By.CSS_SELECTOR, '[data-count="activity"]').text, "0")
        self.assertFalse(ActivityLog.objects.filter(pk=activity.pk).exists())
        self.assertNoReload()

    def test_invite_marks_friend_without_reload(self):
        budi = get_user_model().objects.create_user("budi", password="x")
        Follow.objects.create(follower=budi, following=self.ana)
        event = Event.objects.create(creator=self.staff, title="Bersih", quota=10, event_date=timezone.now() + timedelta(days=1))
        event.participants.add(self.ana)
        self.login(self.ana)
        self.open(reverse("apps.gamification:event_invite", args=[event.pk]))
        self.browser.find_element(By.CSS_SELECTOR, f'input[name="friends"][value="{budi.pk}"]').click()
        self.browser.find_element(By.CSS_SELECTOR, ".lb-invite-actions .ad-btn-primary").click()
        self.assertIn("Ajakan terkirim ke 1 teman", self.toast_text())
        self.wait(lambda b: "Sudah diajak" in b.find_element(By.CSS_SELECTOR, ".lb-invite-list").text)
        box = self.browser.find_element(By.CSS_SELECTOR, f'input[name="friends"][value="{budi.pk}"]')
        self.assertFalse(box.is_enabled())
        self.assertNoReload()
