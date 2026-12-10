# Grade Management System

A web application that replaces Excel for managing student grades in a school.
Project for the **Software Engineering Fundamentals** course (first year).

## The problem

Grades are kept in separate Excel files by each professor. Formulas break, files get lost or
overwritten, students cannot consult their grades, and the major supervisor has no simple way
to see whether a class or a student is improving.

## The solution

| Role | What they can do |
|------|------------------|
| **Administrator** | Manage majors, classes, semesters, modules, professors and students (with photos); assign professors to modules and set submission deadlines |
| **Professor** | Define evaluation components (midterm, final, practical work, project, participation…) and their weights; enter grades while seeing each student's photo and full name; edit until the submission deadline, then submit; enter retake grades |
| **Coordinator** (major supervisor) | See all grades and statistics of their major's class: averages, pass rates, distributions, class and student trends, at-risk students; export grades to Excel |
| **Student** | Consult their own grades, averages and module results |

### Grading rules

- Grades are out of 20. Module average = sum of (component grade × weight / 100); weights total 100.
- **≥ 10** validated · **5 to < 10** validated by compensation if the semester average is ≥ 10, otherwise retake · **< 5** failed.
- Grades can only be edited before the module's submission deadline.

## Tech stack

Python 3.12+ · Django 5 · SQLite · Bootstrap 5 · Chart.js · openpyxl · Pillow

## Repository structure

```
grade-management-system/
  gradesys/        project settings and root URLs
  accounts/        users, roles, login/logout, permissions
  academics/       majors, classes, semesters, modules, students, professors, student portal
  grades/          evaluation components, grade entry, calculations
  stats/           coordinator dashboard, trends, Excel export
  templates/       shared templates (base.html, login)
  static/          CSS
  docs/diagrams/   UML diagrams (PlantUML sources)
```

## Installation

Requirements: Python 3.12 or newer and Git.

```bash
git clone https://github.com/IamANIR/grade-management-system.git
cd grade-management-system
python -m venv .venv
.venv\Scripts\activate          # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser  # your administrator account
python manage.py runserver
```

Open http://127.0.0.1:8000 and log in. The administrator manages all data at http://127.0.0.1:8000/admin/.

## Demo data

```bash
python manage.py seed_demo
```

This fills the database with a small demo school: 2 majors (IA, DS) with one class each, 2 semesters,
6 modules (12 module offerings), 4 professors, 20 students with placeholder photos, evaluation components
and realistic grades (students who improve, who drop, who are at risk, and one failed module).
Semester 1 is submitted; Semester 2 is open for grade entry (one module is locked because its deadline has passed).
The command can be run again at any time: it never creates duplicates and puts the demo data back to its original state.

**The password of every demo account is `demo1234`** (for local demos only).

| Role | Usernames | Notes |
|------|-----------|-------|
| Administrator | `admin` | manages everything in `/admin/` |
| Coordinator | `coord1` (IA), `coord2` (DS) | see the class of their major |
| Professor | `prof1` to `prof4` | `prof1` teaches Programming and Algorithms |
| Student | `student01` to `student20` | `student01` to `student10` are in IA, the others in DS |

## Running the tests

```bash
python manage.py test
```

## Pages

| URL | Page | Access |
|-----|------|--------|
| `/` | Redirects to the home page of the user's role | logged in |
| `/login/`, `/logout/` | Log in / log out | everyone |
| `/admin/` | Administration | administrator |
| `/student/` | My grades | student |
| `/professor/` | My modules, components, grade entry, submit, retake | professor |
| `/coordinator/` | Dashboard, module statistics, student progress, Excel export | coordinator, administrator |

## Team and branches

| Member | Name | GitHub | Work package | Branch |
|--------|------|--------|--------------|--------|
| A | Anir | [@IamANIR](https://github.com/IamANIR) | Foundation & integration | `feature/foundation` |
| B | Hamza | [@hadakkhona](https://github.com/hadakkhona) | Academic data, student portal & design | `feature/academics` |
| C | Houda | [@houdadriouch4-arch](https://github.com/houdadriouch4-arch) | Grade entry & calculations | `feature/grades` |
| D | Aymane | [@Lord8Bits](https://github.com/Lord8Bits) | Statistics, export & testing | `feature/statistics` |

## Workflow

1. Never push to `main` directly. Work on your branch.
2. Before each work session: `git checkout main`, `git pull`, then `git checkout <your-branch>` and `git merge main`.
3. Commit often with clear messages, push, and open a pull request to `main` when a feature is ready.
4. Move your task cards on the project board: To do → In progress → Review → Done.
5. Run `python manage.py test` before opening a pull request. All tests must pass.
