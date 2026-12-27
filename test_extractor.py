#!/usr/bin/env python3

from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import patch

from extractor import PYTHON_RSS, Job, bwd_display_title, bwd_title, dedupe, favicon_url, key_for, normalize_date, normalize_location, parse_bwd_jobs, parse_djangojobboard_jobs, parse_python_jobs, parse_salary, write_rss


class ExtractorUnitTests(unittest.TestCase):
    def test_dedupe_keeps_richer_record(self) -> None:
        sparse = Job(
            id="1",
            title="Senior Django Developer",
            company="Acme",
            url="https://example.com/1",
            source="python.org",
            full_offer_text="short",
        )

        rich = Job(
            id="2",
            title="Senior Django Developer @ Acme",
            company="Acme",
            url="https://example.com/2",
            source="builtwithdjango.com",
            location="Remote",
            skills=["Django"],
            full_offer_text="long long text",
            apply_url="https://apply.example.com/job",
            company_url="https://apply.example.com",
            image_url=favicon_url("https://apply.example.com"),
        )

        out, stats = dedupe([sparse, rich])

        self.assertEqual(stats["duplicates_removed"], 1)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0].url, "https://example.com/2")

    def test_favicon_url_pattern(self) -> None:
        icon = favicon_url("https://example.com")
        self.assertIsNotNone(icon)
        self.assertIn("t0.gstatic.com/faviconV2", icon)
        self.assertIn("url=https://example.com", icon)

    def test_key_normalizes_title_variants(self) -> None:
        a = key_for("Senior Django Developer, Acme", "Acme")
        b = key_for("Senior Django Developer @ Acme", "Acme")
        self.assertEqual(a, b)

    def test_parse_salary_ignores_punctuation_noise(self) -> None:
        self.assertIsNone(parse_salary("hello, world"))
        self.assertIsNone(parse_salary("Raised 3.1M and growing month-on-month"))
        self.assertEqual(parse_salary("Salary: $120,000 - $150,000"), "$120,000 - $150,000")
        self.assertEqual(parse_salary("Salary: £47,922 + profit share per year"), "£47,922")
        self.assertEqual(parse_salary("Deal: £70k - £90k + Up to 2% Equity"), "£70k - £90k")
        self.assertEqual(parse_salary("The annual salary is $160,000–$300,000, plus equity."), "$160,000–$300,000")

    def test_parse_python_jobs_keeps_rss_item_when_detail_page_404s(self) -> None:
        rss = """
        <rss>
          <channel>
            <item>
              <title>Senior Django Developer, Acme</title>
              <link>https://www.python.org/jobs/1234/</link>
              <description>Remote Django role</description>
              <pubDate>Sun, 15 Mar 2026 12:00:00 +0000</pubDate>
            </item>
          </channel>
        </rss>
        """

        with (
            patch("extractor.fetch", return_value=rss),
            patch("extractor.fetch_optional", return_value=None) as fetch_optional,
        ):
            jobs = parse_python_jobs()

        fetch_optional.assert_called_once_with("https://www.python.org/jobs/1234/")
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].id, "1234")
        self.assertEqual(jobs[0].company, "Acme")
        self.assertEqual(jobs[0].summary, "Remote Django role")
        self.assertEqual(jobs[0].date_posted, "2026-03-15T12:00:00+00:00")
        self.assertIsNone(jobs[0].apply_url)
        self.assertIsNone(jobs[0].company_url)

    def test_normalize_date_handles_builtwithdjango_format(self) -> None:
        self.assertEqual(normalize_date("Feb. 2, 2026, 7:53 p.m."), "2026-02-02T19:53:00+00:00")
        self.assertEqual(normalize_date("April 1, 2026, 5:50 p.m."), "2026-04-01T17:50:00+00:00")

    def test_parse_djangojobboard_jobs_uses_structured_data(self) -> None:
        rss = """
        <rss>
          <channel>
            <item>
              <title>Solutions Architect - Python (Client-facing)</title>
              <link>https://djangojobboard.com/1303/solutions-architect-python-client-facing-jetbrains/</link>
              <description>&lt;p&gt;Support enterprise Python customers.&lt;/p&gt;</description>
              <guid>https://djangojobboard.com/1303/solutions-architect-python-client-facing-jetbrains/</guid>
            </item>
          </channel>
        </rss>
        """
        page = """
        <script type="application/ld+json">
        {
          "@context": "https://schema.org/",
          "@type": "JobPosting",
          "title": "Solutions Architect - Python (Client-facing)",
          "datePosted": "2026-03-10T15:54:20.515925+00:00",
          "employmentType": "FULL_TIME",
          "hiringOrganization": {
            "@type": "Organization",
            "name": "JetBrains",
            "sameAs": "",
            "logo": "https://www.google.com/s2/favicons?sz=128&domain=www.jetbrains.com"
          },
          "jobLocation": {
            "@type": "Place",
            "address": {
              "@type": "PostalAddress",
              "addressLocality": "United States"
            }
          },
          "jobLocationType": "TELECOMMUTE",
          "applicationContact": {
            "@type": "ContactPoint",
            "url": "https://job-boards.eu.greenhouse.io/jetbrains/jobs/4775640101"
          },
          "skills": "Python, APIs, Enterprise",
          "identifier": {
            "@type": "PropertyValue",
            "name": "djangojobboard.com",
            "value": "1303"
          }
        }
        </script>
        <div class="w-full max-w-none prose prose-md prose-a:bg-yellow-300 prose-a:underline md:prose-lg">
          <p>Support enterprise Python customers building with modern tooling.</p>
        </div>
        """

        with patch("extractor.fetch", side_effect=[rss, page]):
            jobs = parse_djangojobboard_jobs()

        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].id, "1303")
        self.assertEqual(jobs[0].source, "djangojobboard.com")
        self.assertEqual(jobs[0].company, "JetBrains")
        self.assertEqual(jobs[0].location, "Remote, United States")
        self.assertEqual(jobs[0].date_posted, "2026-03-10T15:54:20.515925+00:00")
        self.assertEqual(jobs[0].employment_type, "full-time")
        self.assertEqual(jobs[0].company_url, "https://www.jetbrains.com")
        self.assertEqual(jobs[0].apply_url, "https://job-boards.eu.greenhouse.io/jetbrains/jobs/4775640101")
        self.assertEqual(jobs[0].skills, ["Python", "APIs", "Enterprise"])

    def test_normalize_location_cleans_short_hand_formats(self) -> None:
        self.assertEqual(normalize_location("Remote, (USA only)"), "Remote, USA only")
        self.assertEqual(normalize_location("Hybrid (NYC - Union Square)"), "Hybrid, NYC - Union Square")
        self.assertEqual(normalize_location("Menlo Park, CA (Hybrid 2-3 days/week)"), "Menlo Park, CA (Hybrid 2-3 days/week)")

    def test_write_rss_uses_normalized_job_date(self) -> None:
        payload = {
            "jobs": [
                {
                    "id": "software-engineer",
                    "title": "Software Engineer @ RINSE",
                    "url": "https://builtwithdjango.com/jobs/2310/software-engineer",
                    "dedupe_key": "software engineer|rinse",
                    "date_posted": normalize_date("Feb. 2, 2026, 7:53 p.m."),
                    "summary": "Remote Django role",
                    "company": "RINSE",
                    "location": "Remote",
                    "salary": None,
                    "company_url": "https://rinse.com",
                    "apply_url": "https://rinse.com/jobs/software-engineer",
                    "image_url": "https://example.com/icon.png",
                }
            ]
        }

        out = Path("/tmp/test_django_jobs_feed.xml")
        write_rss(payload, out)
        xml = out.read_text(encoding="utf-8")

        self.assertIn("<pubDate>Mon, 02 Feb 2026 19:53:00 +0000</pubDate>", xml)

    def test_parse_bwd_jobs_uses_company_domain_not_redirect_domain(self) -> None:
        listing = '<a href="/jobs/2310/software-engineer">Software Engineer</a>'
        page = """
        <meta property="og:image" content="http://res.cloudinary.com/built-with-django/image/upload/v1764751418/user-profile-image-prod/www.rinse.com" />
        <h1 class="text-center">Software Engineer @ <a href="">RINSE</a></h1>
        <div class="prose md:prose-lg"><p>RINSE is looking for a Software Engineer</p></div>
        <p class="text-lg text-gray-800">Location: <b>Remote</b></p>
        <p class="text-lg text-gray-800">Job Posted: <b>Feb. 2, 2026, 7:53 p.m.</b></p>
        <a href="https://gettjalerts.com/jobs/eaf43cde-bdf4-4873-858d-fc6f27da6a65">Apply for this position</a>
        <script type="application/ld+json">
        {
          "@context": "https://schema.org",
          "@type": "JobPosting",
          "name": "Software Engineer",
          "title": "Software Engineer",
          "jobLocation": {"@type": "Place", "address": "Remote"},
          "description": "RINSE is looking for a Software Engineer",
          "datePosted": "Feb. 2, 2026, 7:53 p.m.",
          "employmentType": "full-time",
          "url": "https://gettjalerts.com/jobs/eaf43cde-bdf4-4873-858d-fc6f27da6a65",
          "directApply": true,
          "hiringOrganization": {"@type": "Organization", "name": "RINSE"}
        }
        </script>
        """

        with patch("extractor.fetch", side_effect=[listing, page]):
            jobs = parse_bwd_jobs()

        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].company_url, "https://www.rinse.com")
        self.assertEqual(jobs[0].apply_url, "https://gettjalerts.com/jobs/eaf43cde-bdf4-4873-858d-fc6f27da6a65")
        self.assertIn("url=https://www.rinse.com", jobs[0].image_url)

    def test_parse_bwd_jobs_handles_redesigned_markup_and_postal_address(self) -> None:
        listing = '<a href="/jobs/2478/backend-software-engineer">Backend Software Engineer</a>'
        page = """
        <h1 class="bw-heading-lg mt-6">Backend Software Engineer</h1>
        <a class="bw-button bw-button-primary w-full"
           href="https://jobs.ashbyhq.com/outset/55d672a5?utm_source=builtwithdjango.com"
           target="_blank">
          Apply for this role
        </a>
        <dl>
          <div>
            <dt>Location</dt>
            <dd>Hybrid · San Francisco, CA, US · 4 days in office</dd>
          </div>
          <div>
            <dt>Salary</dt>
            <dd>$160,000 - $300,000</dd>
          </div>
        </dl>
        <div class="bw-prose prose max-w-none md:prose-lg">
          <p>Outset runs AI interviews using Django and PostgreSQL.</p>
        </div>
        <script type="application/ld+json">
        {
          "@context": "https://schema.org",
          "@type": "JobPosting",
          "title": "Backend Software Engineer",
          "description": "<p>Outset runs AI interviews using Django and PostgreSQL.</p>",
          "datePosted": "2026-12-14T17:59:35.889000+00:00",
          "url": "https://builtwithdjango.com/jobs/2478/backend-software-engineer",
          "hiringOrganization": {"@type": "Organization", "name": "Outset", "sameAs": "https://outset.ai/"},
          "employmentType": "FULL_TIME",
          "jobLocation": {
            "@type": "Place",
            "address": {
              "@type": "PostalAddress",
              "addressLocality": "San Francisco",
              "addressRegion": "CA",
              "addressCountry": "United States"
            }
          }
        }
        </script>
        """

        with patch("extractor.fetch", side_effect=[listing, page]):
            jobs = parse_bwd_jobs()

        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].title, "Backend Software Engineer")
        self.assertEqual(jobs[0].company, "Outset")
        self.assertEqual(jobs[0].location, "Hybrid · San Francisco, CA, US · 4 days in office")
        self.assertEqual(jobs[0].salary, "$160,000 - $300,000")
        self.assertEqual(jobs[0].employment_type, "full-time")
        self.assertEqual(jobs[0].apply_url, "https://jobs.ashbyhq.com/outset/55d672a5?utm_source=builtwithdjango.com")
        self.assertEqual(jobs[0].company_url, "https://outset.ai")
        self.assertIn("Django", jobs[0].skills)

    def test_parse_bwd_jobs_falls_back_to_postal_address_dict(self) -> None:
        listing = '<a href="/jobs/2479/middle-backend-developer-python">Middle Backend Developer</a>'
        page = """
        <h1 class="bw-heading-lg mt-6">Middle Backend Developer (Python)</h1>
        <script type="application/ld+json">
        {
          "@context": "https://schema.org",
          "@type": "JobPosting",
          "title": "Middle Backend Developer (Python)",
          "description": "<p>Write Python and Django APIs.</p>",
          "datePosted": "2026-12-10T17:30:33.373000+00:00",
          "url": "https://builtwithdjango.com/jobs/2479/middle-backend-developer-python",
          "hiringOrganization": {"@type": "Organization", "name": "MasterBorn", "sameAs": "https://masterborn.com/"},
          "employmentType": "FULL_TIME",
          "jobLocation": {
            "@type": "Place",
            "address": {
              "@type": "PostalAddress",
              "addressLocality": "Wrocław",
              "addressCountry": "Poland"
            }
          },
          "jobLocationType": "TELECOMMUTE"
        }
        </script>
        """

        with patch("extractor.fetch", side_effect=[listing, page]):
            jobs = parse_bwd_jobs()

        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].location, "Remote, Wrocław, Poland")
        self.assertEqual(jobs[0].full_offer_text, "Write Python and Django APIs.")
        self.assertIsNone(jobs[0].apply_url)
        self.assertEqual(jobs[0].company_url, "https://masterborn.com")

    def test_bwd_title_strips_unmatched_closing_paren(self) -> None:
        self.assertEqual(bwd_title("B2B SaaS) @ <a href=\"\">Weave Bio</a>", "https://builtwithdjango.com/jobs/2378/b2b-saas"), "B2B SaaS @ Weave Bio")

    def test_bwd_display_title_marks_multi_role_posts(self) -> None:
        self.assertEqual(
            bwd_display_title(
                "B2B SaaS @ Weave Bio",
                "Weave Bio",
                "Weave Bio has developed an AI-native platform. Hiring multiple full-time roles including Senior and Staff Backend and Frontend Engineers.",
            ),
            "Multiple roles @ Weave Bio",
        )


if __name__ == "__main__":
    unittest.main()
