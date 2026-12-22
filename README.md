# PetCare — Veterinary Clinic Appointment & Pet Records System

PetCare is an offline, menu-driven Python application for a small veterinary clinic. Staff can register owners and pets, manage veterinarian availability, document appointments and visits, track vaccination dates entered by staff, record payments, and generate clinic reports.

## Problem and objectives

Manual clinic records make it difficult to spot appointment overlaps, retrieve a pet's history, track follow-ups, and reconcile bills with payments. PetCare centralizes these records, protects links between them, and calculates summaries from the stored data. Staff supply all visit notes, service descriptions, vaccine names, and dates.

## Run the application

PetCare targets Python 3.10 or newer, including Python 3.13, and uses only the standard library. Extract the entire project before opening its files.

**Python IDLE**

1. Open IDLE, then select **File → Open** and choose the project's `main.py`.
2. Press **F5** or choose **Run → Run Module**.
3. Enter menu choices in the IDLE Shell. Use `00` to go back or exit. Blank fields during an update retain displayed defaults. In a visit form, type `-` to clear a follow-up date.

**VS Code or PowerShell**

Open the `PetCare` folder in VS Code, select your Python interpreter, and run:

```powershell
python main.py
python -m unittest discover -v
python -m compileall -q .
```

On Windows, `py -3.13 main.py` also works if Python 3.13 is installed and the Python launcher is available. Normal startup creates missing initial files and the default service catalog. Data and report paths are relative to the project, regardless of the working directory.

**Demo data**

Use a separate folder to preview the fictional demonstration records:

```powershell
python seed_data.py --data-dir demo_data
python main.py --data-dir demo_data --reports-dir demo_reports
```

Running `python seed_data.py` writes to the default clinic data directory. When the target contains clinic records or customized services, the command requires the exact confirmation `REPLACE`. Make a backup before replacing real data. The demo creates 10 owners, 15 pets, 5 veterinarians and 40 appointments, with mixed statuses, visit notes, payments and reminders. The dates are calculated relative to the day the command runs. Sample vaccine entries are fictional.

## Features and architecture

The CLI calls domain services, which validate input and construct immutable dataclass records. The storage class loads snapshots, validates schemas and cross-file references, and writes updates atomically per file. For related changes, such as adding a visit and completing an appointment, it first persists a transaction journal. If a save is interrupted after journal creation, the next startup replays the pending writes. If a file is malformed, startup stops with an error and preserves the file. Restore a known-good copy and restart.

```text
PetCare/
  main.py, config.py, models.py, storage.py, validators.py, utils.py
  services/
    __init__.py
    owner_service.py, pet_service.py, vet_service.py
    appointment_service.py, visit_service.py, vaccination_service.py
    billing_service.py, analytics_service.py, report_service.py
  data/
    owners.csv, pets.csv, veterinarians.csv
    appointments.json, visits.json, vaccinations.json
    bills.json, payments.json, services.json
    id_counters.json (created on the first mutation)
  reports/ (export destination)
  tests/
    __init__.py
    test_appointments.py, test_billing.py, test_storage.py
    test_analytics.py, test_validation.py, test_workflow.py
  seed_data.py
  README.md
```

| Record | Relationships |
| --- | --- |
| Owner | One owner can have multiple pets. |
| Pet | Each pet belongs to one owner and may have appointments and vaccination records. Visits are linked through appointments. |
| Veterinarian | Each veterinarian sets weekly working days and hours and can have many appointments. |
| Appointment | References one pet, one veterinarian and one service category. Can have one visit and one bill. |
| Visit | References a completed appointment. May contain one staff-entered follow-up date. |
| Vaccination | References one pet, with staff-entered administration and due dates. |
| Bill | References a completed appointment and snapshots the service price. |
| Payment | References a bill. A bill can receive multiple payments up to the outstanding amount. |
| Service category | Stores name, current price and active state. Deactivated categories remain available to historical records. |

Each record type has its own ID prefix and persisted high-water mark. Related records prevent accidental deletion of owners, pets or veterinarians. Include `id_counters.json` when backing up a data directory, and copy the whole directory while PetCare is closed. Keep data and reports private because they contain contact information and clinic notes.

### Python concepts

Dataclasses provide constructors, typed record fields and value equality. Their serialization methods convert monetary values to decimal strings. Classes encapsulate storage and business rules. Sets and dictionaries track relationships and uniqueness. Comprehensions and `filter` implement search and selection, while `map` and lambdas support formatting and sort keys. `Counter` and `statistics.mean` calculate dashboard values. Context managers, `pathlib`, exception handling, temporary files and UTF-8 keep file operations predictable.

## Scheduling and billing rules

- A reservation must fit the selected vet's working day and hours. A conflict exists when `new_start < existing_end and new_end > existing_start` for any scheduled appointment with the same vet or pet. Adjacent bookings are valid. Rescheduling excludes the current reservation from comparisons.
- Appointments start Scheduled. Clinic staff can cancel one, mark it Missed after its scheduled start, or complete it by recording a visit. Completed, Cancelled and Missed are final. Available slots are offered in blocks of the selected duration starting from opening time. Staff can book an available custom start time.
- A completed appointment can have one bill. Charges are rounded to two decimals using Decimal and round-half-up. The total is base service charge plus additional fees minus the fixed discount. A zero total is Paid. Other bills are Unpaid until the first payment, Partially Paid until the balance reaches zero, and Paid once settled.
- Vaccination and follow-up reminders use an inclusive window from today through today plus seven days by default. A more recent vaccination for the same pet and vaccine name supersedes the older reminder. The full history remains available.

## Dashboard and report definitions

Date ranges are inclusive. Appointment statistics use appointment date, financial statistics use bill date, and reminder filtering uses due or follow-up date. Owner, pet and vet registrations are current totals. Collected revenue is the amount actually posted to the selected bills through the range end, or through the latest recorded payment if the end is blank.

| Metric | Calculation |
| --- | --- |
| Completion and cancellation percentages | Status count ÷ all appointments in scope × 100. Returns zero when there are no appointments. |
| Most frequently requested service | Highest appointment count by category, including all recorded statuses. |
| Workload | Non-cancelled appointments per vet, including Scheduled, Completed and Missed. Vets with zero appointments are included. |
| Completed consultations | Completed appointments per vet. |
| Peak days and slots | Highest appointment counts by weekday and by start-hour bucket. Joint leaders are displayed together. |
| Billed, collected and outstanding | Sum of bill totals, sum of qualifying posted payments, and their difference. |
| Average bill | Arithmetic mean of bill totals, overall and by service. |
| Service revenue | Billed totals and actual collections grouped by the billed service category. |

Reports cover clinic summary, pet visit and vaccination histories, vet schedule, daily appointments, service revenue, upcoming follow-ups, upcoming vaccinations, outstanding payments and appointment summary. Each can be viewed and saved as TXT or CSV with a generation timestamp. Bills can also be exported as text invoices.

### Sample menu workflow

```text
  01. Pet Owner Management
  02. Pet Management
  03. Veterinarian Management
  04. Appointment Management
  ...
  09. Clinic Analytics Dashboard
  10. Reports and Data Management
  00. Exit
```

Example invoice from the scripted test: INR 500.00 base + INR 50.00 fees − INR 20.00 discount = INR 530.00. An INR 100.00 payment leaves INR 430.00 outstanding with status **Partially Paid**.

## Verification and traceability

Tests use temporary directories. The scripted CLI test enters menu choices from registration through analytics, then reopens the saved files and checks the invoice and CSV report. It uses a fixed booking clock so the appointment remains valid regardless of when the test runs. The demo test checks counts and relationships and exports each report to both formats.

| Requirement | Implementation | Verification |
| --- | --- | --- |
| 1. Offline standard-library Python, IDLE-compatible CLI and OOP | All runtime modules, CLI uses standard input and output | Syntax check, menu smoke test |
| 2. Modular folder and file layout | Project tree, `storage.py` | Startup, import and persistence checks |
| 3. Eight models, serialization and persistent IDs | `models.py`, `storage.py` | `test_storage.py`, CLI restart verification |
| 4. Main menu, submenus, back/exit and invalid input | `main.py`, `validators.py` | `test_workflow.py` plus menu launch |
| 5. Owner register/list/search/update/delete, contacts, owner pets | `owner_service.py`, `main.py` | `test_validation.py` and scripted registration |
| 6. Pet register/list/search/update/delete, age, profile and histories | `pet_service.py`, `models.py`, `visit_service.py`, `vaccination_service.py`, `main.py` | `test_validation.py`, `test_workflow.py` |
| 7. Vet register/list/search/update/delete, availability and schedules | `vet_service.py`, `appointment_service.py`, `main.py` | `test_appointments.py`, `test_validation.py`, report test |
| 8. Booking, lookup, filter, rescheduling, cancellations, transitions, intervals and slots | `appointment_service.py`, `validators.py`, `main.py` | `test_appointments.py`, CLI booking smoke |
| 9. Staff visit notes, history, follow-ups, edits and completion | `visit_service.py`, `main.py` | `test_appointments.py`, `test_storage.py`, `test_workflow.py` |
| 10. Vaccination CRUD without deletion, histories, search, upcoming and overdue | `vaccination_service.py`, `main.py` | `test_validation.py`, demo/report test |
| 11. Default categories, add, list, reprice, deactivate with history | `config.py`, `billing_service.py`, `main.py` | `test_billing.py`, demo test |
| 12. Decimal invoices, payments, status filters, searches and text export | `billing_service.py`, `report_service.py`, `main.py` | `test_billing.py`, CLI invoice export |
| 13. Date-filtered dashboard with rankings, bars, billed vs. collected and reminders | `analytics_service.py`, `main.py` | `test_analytics.py`, CLI dashboard smoke |
| 14. Ten console reports with TXT and CSV export | `report_service.py`, `main.py` | All 20 format/report combinations in `test_workflow.py` |
| 15. CSV/JSON persistence, initialization, validation and crash recovery | `storage.py` | `test_storage.py`, CLI restart verification |
| 16. Reusable validators, expected exceptions and destructive confirmations | `validators.py`, `main.py`, domain services | `test_validation.py`, booking/billing rules and menu smoke |
| 17. Explicit, validated, date-relative demo with replacement confirmation | `seed_data.py` | `test_workflow.py`, demo command |
| 18. Automated regression tests with isolated data | `tests/` | `python -m unittest discover -v` |
| 19. Project, algorithms, setup, sample output and traceability documentation | `README.md` | Review against the requested documentation |
| 20. Complete application, demo, syntax checks and end-to-end smoke test | `main.py`, services, storage, seeds and tests | `compileall`, `unittest`, CLI smoke |

## Limitations and future enhancements

Run one PetCare process per data directory. Storage rewrites the affected files and is sized for a small clinic or a college demonstration. Dates and times use the clinic computer's local clock. The application records staff input and manual payments. Future work could add staff accounts, audit history, scheduled backups, larger multi-user storage, and reminder notifications.
