from calendar import monthrange
from datetime import date, timedelta

from .planning_models import AbsenceCode, EmployeePlanning, PlanningResponse


SAMPLE_YEAR = 2026
SAMPLE_MONTH = 12
DEFAULT_PLANNING_START = date(SAMPLE_YEAR, SAMPLE_MONTH, 1)
DEFAULT_PLANNING_END = date(SAMPLE_YEAR, SAMPLE_MONTH, monthrange(SAMPLE_YEAR, SAMPLE_MONTH)[1])
SAMPLE_CALENDAR_START = date(2026, 1, 1)
SAMPLE_CALENDAR_END = date(2027, 12, 31)
SAMPLE_SITE_HOLIDAYS = {
    "Sargans": frozenset({date(SAMPLE_YEAR, SAMPLE_MONTH, 25)}),
    "Walenstadt": frozenset({date(SAMPLE_YEAR, SAMPLE_MONTH, 25)}),
}


def _sample_employee(
    employee_number: str,
    first_name: str,
    last_name: str,
    department: str,
    location: str,
    entries: dict[int, AbsenceCode],
) -> EmployeePlanning:
    return EmployeePlanning(
        employee_number=employee_number,
        first_name=first_name,
        last_name=last_name,
        department=department,
        location=location,
        absences={
            date(SAMPLE_YEAR, SAMPLE_MONTH, day): code for day, code in entries.items()
        },
    )


SAMPLE_PLANNING = PlanningResponse(
    calendar_start=SAMPLE_CALENDAR_START,
    calendar_end=SAMPLE_CALENDAR_END,
    days=[
        SAMPLE_CALENDAR_START + timedelta(days=offset)
        for offset in range((SAMPLE_CALENDAR_END - SAMPLE_CALENDAR_START).days + 1)
    ],
    employees=[
        _sample_employee("1001", "Lina", "Bergmann", "Produktion", "Walenstadt", {2: "F", 3: "F", 4: "F", 25: "FT"}),
        _sample_employee("1002", "Noah", "Falk", "Produktion", "Walenstadt", {8: "HF", 16: "KS", 17: "KS", 25: "FT"}),
        _sample_employee("1003", "Mira", "Hofstetter", "Produktion", "Walenstadt", {10: "UK", 11: "UK", 25: "FT"}),
        _sample_employee("1004", "Elia", "Kunz", "Logistik", "Walenstadt", {4: "UA", 21: "PF", 22: "PF", 23: "PF", 25: "FT"}),
        _sample_employee("1005", "Nora", "Linden", "Logistik", "Walenstadt", {7: "KS", 14: "HF", 25: "FT"}),
        _sample_employee("1006", "Levi", "Mäder", "Verwaltung", "Walenstadt", {17: "F", 18: "F", 25: "FT"}),
        _sample_employee("1007", "Alina", "Meier", "Produktion", "Sargans", {1: "UA", 9: "PF", 10: "PF", 11: "PF", 25: "FT"}),
        _sample_employee("1008", "Jonas", "Roth", "Produktion", "Sargans", {7: "UK", 8: "UK", 25: "FT"}),
        _sample_employee("1009", "Mila", "Schmid", "Logistik", "Sargans", {8: "KS", 9: "KS", 25: "FT", 28: "F", 29: "F"}),
        _sample_employee("1010", "Finn", "Seiler", "Logistik", "Sargans", {3: "HF", 15: "UA", 25: "FT", 30: "PF", 31: "PF"}),
        _sample_employee("1011", "Lea", "Sommer", "Verwaltung", "Sargans", {10: "F", 11: "F", 25: "FT"}),
        _sample_employee("1012", "Luca", "Wenger", "Verwaltung", "Sargans", {11: "HF", 21: "UA", 25: "FT"}),
    ],
)
