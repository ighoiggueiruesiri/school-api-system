"""
Dropdowns in the frontend are fed by the paginated list endpoints. These tests
pin down what they rely on: pages of 10 by default, up to 200 on request, a
usable `count`/`next`, server-side search, and ?ordering= for alphabetical lists.
"""
from datetime import date

from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from school.models import ClassRoom, Student, Term

User = get_user_model()


class DropdownListTests(APITestCase):
    def setUp(self):
        self.admin   = User.objects.create_user(email="a@example.com", password="Password123", role="admin")
        self.teacher = User.objects.create_user(email="t@example.com", password="Password123", role="teacher")
        self.other_teacher = User.objects.create_user(email="t2@example.com", password="Password123", role="teacher")
        self.parent  = User.objects.create_user(email="p@example.com", password="Password123", role="parent")

        self.klass = ClassRoom.objects.create(name="Primary 3", level=3, teacher=self.teacher)
        self.other = ClassRoom.objects.create(name="Primary 4", level=4, teacher=self.other_teacher)

        # 25 students in one class (more than a page), 3 in another
        first_names = [f"Kid{chr(65 + i)}" for i in range(25)]
        for i, fn in enumerate(first_names):
            Student.objects.create(
                admission_number=f"ADM-{i:04d}", first_name=fn, last_name="Okafor",
                date_of_birth=date(2018, 1, 1), gender="male", is_active=True, current_class=self.klass,
            )
        for i in range(3):
            Student.objects.create(
                admission_number=f"OTH-{i:04d}", first_name=f"Other{i}", last_name="Eze",
                date_of_birth=date(2018, 1, 1), gender="female", is_active=True, current_class=self.other,
            )
        self.url = reverse("students-list")

    # ---- paging ----------------------------------------------------------

    def test_default_page_is_10_and_reports_total(self):
        self.client.force_authenticate(self.admin)
        r = self.client.get(self.url)
        self.assertEqual(len(r.data["results"]), 10)
        self.assertEqual(r.data["count"], 28)
        self.assertIsNotNone(r.data["next"])      # this is why a bare .list() hides most students

    def test_page_size_200_returns_everyone(self):
        self.client.force_authenticate(self.admin)
        r = self.client.get(self.url, {"page_size": 200})
        self.assertEqual(len(r.data["results"]), 28)
        self.assertIsNone(r.data["next"])

    def test_walking_the_pages_returns_every_student_once(self):
        """What fetchAllPages() does in the frontend."""
        self.client.force_authenticate(self.admin)
        seen, page = [], 1
        while True:
            r = self.client.get(self.url, {"page": page, "page_size": 10})
            seen += [s["id"] for s in r.data["results"]]
            if not r.data["next"]:
                break
            page += 1
        self.assertEqual(len(seen), 28)
        self.assertEqual(len(set(seen)), 28)

    def test_whole_class_is_available_for_attendance_marking(self):
        self.client.force_authenticate(self.teacher)
        r = self.client.get(self.url, {"classroom": self.klass.id, "is_active": "true", "page_size": 200})
        self.assertEqual(len(r.data["results"]), 25)

    # ---- teacher scoping --------------------------------------------------

    def test_teacher_only_gets_own_class_in_dropdown(self):
        self.client.force_authenticate(self.teacher)
        r = self.client.get(self.url, {"page_size": 200})
        self.assertEqual(r.data["count"], 25)
        self.assertTrue(all(s["current_class"] == self.klass.id for s in r.data["results"]))

    def test_teacher_search_cannot_reach_other_classes(self):
        self.client.force_authenticate(self.teacher)
        r = self.client.get(self.url, {"search": "Other"})
        self.assertEqual(r.data["count"], 0)

    # ---- search -----------------------------------------------------------

    def test_search_by_first_and_last_name_together(self):
        self.client.force_authenticate(self.admin)
        r = self.client.get(self.url, {"search": "kidc okafor"})
        self.assertEqual([s["first_name"] for s in r.data["results"]], ["KidC"])

    def test_search_by_admission_number(self):
        self.client.force_authenticate(self.admin)
        r = self.client.get(self.url, {"search": "OTH-0001"})
        self.assertEqual(r.data["count"], 1)

    def test_search_still_pages(self):
        self.client.force_authenticate(self.admin)
        r = self.client.get(self.url, {"search": "okafor", "page_size": 20})
        self.assertEqual(r.data["count"], 25)
        self.assertEqual(len(r.data["results"]), 20)
        self.assertIsNotNone(r.data["next"])

    # ---- ordering ---------------------------------------------------------

    def test_ordering_gives_alphabetical_list(self):
        self.client.force_authenticate(self.admin)
        r = self.client.get(self.url, {"ordering": "first_name,last_name", "page_size": 200})
        names = [s["first_name"] for s in r.data["results"]]
        self.assertEqual(names, sorted(names))

    # ---- terms / classrooms / users --------------------------------------

    def test_terms_beyond_first_page_are_reachable_and_searchable(self):
        for year in range(2010, 2024):                     # 14 terms > one page
            Term.objects.create(name="first", academic_year=f"{year}/{year + 1}",
                                start_date=date(year, 9, 1), end_date=date(year, 12, 15))
        self.client.force_authenticate(self.admin)
        first = self.client.get(reverse("terms-list"))
        self.assertEqual(len(first.data["results"]), 10)
        self.assertEqual(first.data["count"], 14)
        everything = self.client.get(reverse("terms-list"), {"page_size": 200})
        self.assertEqual(len(everything.data["results"]), 14)
        hit = self.client.get(reverse("terms-list"), {"search": "2012/2013"})
        self.assertEqual(hit.data["count"], 1)

    def test_user_counts_by_role_for_the_dashboard(self):
        for i in range(12):
            User.objects.create_user(email=f"par{i}@example.com", password="Password123", role="parent")
        self.client.force_authenticate(self.admin)
        r = self.client.get(reverse("users-list"), {"role": "parent", "page_size": 1})
        self.assertEqual(r.data["count"], 13)              # 12 + the one from setUp
        self.assertEqual(len(r.data["results"]), 1)
        t = self.client.get(reverse("users-list"), {"role": "teacher", "page_size": 1})
        self.assertEqual(t.data["count"], 2)

    def test_parent_sees_all_of_their_children(self):
        for i in range(12):
            s = Student.objects.create(
                admission_number=f"KID-{i:04d}", first_name=f"Child{i}", last_name="Many",
                date_of_birth=date(2018, 1, 1), gender="male", is_active=True, current_class=self.klass,
            )
            s.parents.add(self.parent)
        self.client.force_authenticate(self.parent)
        r = self.client.get(self.url, {"page_size": 100})
        self.assertEqual(len(r.data["results"]), 12)


class PickerEndpointTests(APITestCase):
    """Teacher / parent / class pickers: server-side search, ordering, paging."""

    def setUp(self):
        self.admin = User.objects.create_user(email="a@example.com", password="Password123", role="admin")
        self.teacher = User.objects.create_user(
            email="t0@example.com", password="Password123", role="teacher", first_name="Zed", last_name="Last")
        names = ["Bola", "Chidi", "Amaka", "Ngozi", "Tunde", "Ife", "Kemi", "Segun", "Dayo", "Emeka", "Femi", "Gozie"]
        for n in names:                                    # 12 + 1 teachers: more than one page
            User.objects.create_user(email=f"{n.lower()}@school.com", password="Password123",
                                     role="teacher", first_name=n, last_name="Teacher")
        for i in range(15):
            User.objects.create_user(email=f"parent{i}@example.com", password="Password123",
                                     role="parent", first_name=f"Parent{i:02d}", last_name="Okeke")
        for lvl in range(1, 13):                           # 12 classes
            ClassRoom.objects.create(name=f"Primary {lvl}", level=13 - lvl)

    def test_teachers_are_paged_10_at_a_time_and_alphabetical(self):
        self.client.force_authenticate(self.admin)
        url = reverse("users-list")
        p1 = self.client.get(url, {"role": "teacher", "ordering": "first_name,last_name", "page_size": 10, "page": 1})
        p2 = self.client.get(url, {"role": "teacher", "ordering": "first_name,last_name", "page_size": 10, "page": 2})
        self.assertEqual(p1.data["count"], 13)
        self.assertEqual(len(p1.data["results"]), 10)
        self.assertEqual(len(p2.data["results"]), 3)
        names = [u["first_name"] for u in p1.data["results"] + p2.data["results"]]
        self.assertEqual(names, sorted(names))

    def test_teacher_search_covers_the_whole_table_not_just_one_page(self):
        self.client.force_authenticate(self.admin)
        r = self.client.get(reverse("users-list"), {"role": "teacher", "search": "zed last", "page_size": 10})
        self.assertEqual(r.data["count"], 1)               # "Zed" sorts last, i.e. on page 2 without a search

    def test_parent_search_only_returns_parents(self):
        self.client.force_authenticate(self.admin)
        r = self.client.get(reverse("users-list"), {"role": "parent", "search": "Parent14"})
        self.assertEqual([u["first_name"] for u in r.data["results"]], ["Parent14"])
        none = self.client.get(reverse("users-list"), {"role": "parent", "search": "Amaka"})
        self.assertEqual(none.data["count"], 0)            # a teacher's name never shows up in the parent picker

    def test_non_admin_cannot_list_other_users(self):
        self.client.force_authenticate(self.teacher)
        r = self.client.get(reverse("users-list"), {"role": "parent", "page_size": 200})
        self.assertEqual(r.data["count"], 0)

    def test_classrooms_page_search_and_order(self):
        self.client.force_authenticate(self.admin)
        url = reverse("classrooms-list")
        p1 = self.client.get(url, {"ordering": "level,name", "page_size": 10})
        self.assertEqual(len(p1.data["results"]), 10)
        self.assertEqual(p1.data["count"], 12)
        self.assertIsNotNone(p1.data["next"])
        levels = [c["level"] for c in p1.data["results"]]
        self.assertEqual(levels, sorted(levels))
        hit = self.client.get(url, {"search": "Primary 1"})  # matches 1, 10, 11, 12 across the whole table
        self.assertEqual(sorted(c["name"] for c in hit.data["results"]), ["Primary 1", "Primary 10", "Primary 11", "Primary 12"])
        one = self.client.get(url, {"search": "primary 12"})
        self.assertEqual([c["name"] for c in one.data["results"]], ["Primary 12"])

    def test_teacher_only_sees_own_classes_in_class_picker(self):
        mine = ClassRoom.objects.create(name="Mine", level=99, teacher=self.teacher)
        self.client.force_authenticate(self.teacher)
        r = self.client.get(reverse("classrooms-list"), {"page_size": 200})
        self.assertEqual([c["id"] for c in r.data["results"]], [mine.id])

    def test_bad_ordering_field_is_ignored_not_a_500(self):
        self.client.force_authenticate(self.admin)
        r = self.client.get(reverse("users-list"), {"ordering": "password"})
        self.assertEqual(r.status_code, status.HTTP_200_OK)
