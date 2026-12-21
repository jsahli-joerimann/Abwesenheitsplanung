from collections.abc import Callable, Collection, Iterable, Mapping
from datetime import date
from itertools import groupby

from pydantic import BaseModel

from .planning_models import EmployeePlanning, PlanningResponse


class CapacityTotals(BaseModel):
    scheduled_person_days: int
    available_person_days: float
    provisional_days: int
    approved_vacation_days: float


class DailyCapacity(CapacityTotals):
    day: date
    available_people: int
    weekend: bool
    holiday_locations: list[str]


class WeeklyCapacity(CapacityTotals):
    iso_year: int
    iso_week: int
    start_day: date
    end_day: date


class Organization(BaseModel):
    location: str
    company: str
    department: str


class CapacityReport(BaseModel):
    calendar_start: date
    calendar_end: date
    start_day: date
    end_day: date
    locations: list[str]
    departments: list[str]
    departments_by_location: dict[str, list[str]]
    organizations: list[Organization]
    selected_people: int
    totals: CapacityTotals
    days: list[DailyCapacity]
    weeks: list[WeeklyCapacity]


class InvalidCapacitySelection(ValueError):
    pass


def sum_capacity(days: Iterable[DailyCapacity]) -> CapacityTotals:
    totals = CapacityTotals(
        scheduled_person_days=0,
        available_person_days=0,
        provisional_days=0,
        approved_vacation_days=0,
    )
    for day in days:
        totals.scheduled_person_days += day.scheduled_person_days
        totals.available_person_days += day.available_person_days
        totals.provisional_days += day.provisional_days
        totals.approved_vacation_days += day.approved_vacation_days
    return totals


def group_weeks(days: list[DailyCapacity]) -> list[WeeklyCapacity]:
    weeks = []
    for (year, week), group in groupby(days, key=lambda item: item.day.isocalendar()[:2]):
        selected = list(group)
        weeks.append(WeeklyCapacity(
            iso_year=year,
            iso_week=week,
            start_day=selected[0].day,
            end_day=selected[-1].day,
            **sum_capacity(selected).model_dump(),
        ))
    return weeks


def build_capacity_report(
    plan: PlanningResponse,
    holidays: Mapping[str, Collection[date]],
    *,
    start_day: date | None = None,
    end_day: date | None = None,
    location: str | None = None,
    company: str | None = None,
    department: str | None = None,
    can_read_details: Callable[[EmployeePlanning], bool] | None = None,
) -> CapacityReport:
    calendar_start, calendar_end = min(plan.days), max(plan.days)
    start = start_day or calendar_start
    end = end_day or calendar_end
    if not calendar_start <= start <= end <= calendar_end:
        raise InvalidCapacitySelection("Dates must form a range within the available planning calendar")

    departments_by_location: dict[str, set[str]] = {}
    for employee in plan.employees:
        departments = departments_by_location.setdefault(employee.location, set())
        if employee.department:
            departments.add(employee.department)
    locations = sorted(departments_by_location)
    departments = sorted({employee.department for employee in plan.employees if employee.department})
    companies = {employee.company for employee in plan.employees if employee.company}
    if location is not None and location not in locations:
        raise InvalidCapacitySelection("Unknown location")
    if department is not None and department not in departments:
        raise InvalidCapacitySelection("Unknown department")
    if company is not None and company not in companies:
        raise InvalidCapacitySelection("Unknown company")

    employees = [
        employee for employee in plan.employees
        if (location is None or employee.location == location)
        and (company is None or employee.company == company)
        and (department is None or employee.department == department)
    ]
    selected_locations = {employee.location for employee in employees}
    daily = []
    for day in sorted(day for day in plan.days if start <= day <= end):
        weekend = day.weekday() >= 5
        holiday_locations = sorted(place for place in selected_locations
                                   if day in holidays.get(place, ()) or plan.site_absences.get(place, {}).get(day) == "FT")
        scheduled = [
            employee for employee in employees
            if not weekend and employee.location not in holiday_locations
        ]
        codes = [plan.site_absences.get(employee.location, {}).get(day) or employee.absences.get(day) for employee in scheduled]
        detail_codes = [
            employee.absences.get(day) for employee in scheduled
            if can_read_details is None or can_read_details(employee)
        ]
        full = codes.count(None)
        half = codes.count("HF")
        daily.append(DailyCapacity(
            day=day, weekend=weekend, holiday_locations=holiday_locations,
            scheduled_person_days=len(codes),
            available_people=full + half,
            available_person_days=full + 0.5 * half,
            provisional_days=detail_codes.count("PF"),
            approved_vacation_days=detail_codes.count("F") + 0.5 * detail_codes.count("HF"),
        ))

    return CapacityReport(
        calendar_start=calendar_start, calendar_end=calendar_end, start_day=start, end_day=end,
        locations=locations, departments=departments, selected_people=len(employees),
        departments_by_location={name: sorted(departments_by_location[name]) for name in locations},
        organizations=[Organization(location=site, company=firm, department=team) for site, firm, team in sorted({
            (employee.location, employee.company, employee.department) for employee in plan.employees
        })],
        totals=sum_capacity(daily), days=daily, weeks=group_weeks(daily),
    )
