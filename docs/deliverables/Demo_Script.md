# Live demo script (about 6 minutes)

**Before the presentation**
- In the project folder: `python manage.py migrate`, `python manage.py seed_demo`, `python manage.py runserver`.
- Open http://127.0.0.1:8000. Every demo account uses the password **demo1234**.
- Have the GitHub repository open in a second tab.
- Use a private window per account, or log out between accounts.

| # | Who presents | Account | What to show |
|---|---|---|---|
| 1 | Anir | (none) | Login page. A wrong password shows the error, then log in. Each role lands on its own page. |
| 2 | Hamza | `student01` | "My grades": two semesters, components, averages and result badges. The student sees only their own grades. |
| 3 | Houda | `prof1` | "My modules": deadline and status. Open **ALG2 (IA)**, which is still open. |
| 4 | Houda | `prof1` | "Components": the weights must total 100 %. |
| 5 | Houda | `prof1` | "Grade entry": change one grade and save; the module average updates. Try 25 and show that it is refused. |
| 6 | Houda | `prof1` | "Retakes" on **PRG1 (DS)**: only Retake and Failed students are listed, and the higher grade is kept. |
| 7 | Anir | `prof1` | Open http://127.0.0.1:8000/coordinator/ to show the "Access denied" page. |
| 8 | Aymane | `coord1` | Dashboard: semester averages with the trend, pass rate, modules, and the 3 at-risk students. |
| 9 | Aymane | `coord1` | "Details" on **DBS1**: the grade distribution chart. Click **Export Excel** and open the file. |
| 10 | Aymane | `coord1` | "View progress" on an at-risk student: the line chart and the comparisons. |
| 11 | Hamza | `admin` | Administration site: the student list with photos and filters, and a module offering with its deadline. |
| 12 | Anir | (none) | GitHub: the branches, a merged pull request with its review, the board, and the protected main branch. |

**If something goes wrong**
- The charts need an internet connection (Chart.js). Without one, the numbers are still shown.
- If the demo data was changed, run `python manage.py seed_demo` again. It can be run several times.
