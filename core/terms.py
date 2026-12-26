"""A reporting period is an academic year plus one of its three terms."""
from django.http import Http404

from .models import AcademicTerm, AcademicYear


def parse_term(value):
    if value not in ("1", "2", "3"):
        raise Http404("Unknown academic term.")
    return int(value)


def period_context(request, year):
    """Browsing a period never changes the school's active term."""
    value = request.GET.get("term")
    if value == "unassigned":
        term = None
    elif value:
        term = parse_term(value)
    else:
        term = year.current_term if year else None
    return {
        "period_year": year,
        "term": term,
        "term_code": term or "unassigned",
        "term_label": AcademicTerm(term).label if term else "Unassigned",
        "term_choices": AcademicTerm.choices,
        "term_open": bool(year and term and year.open_term == term),
    }


def filter_records(request, records, year_field):
    """Keep the all-years and all-terms views available for historical records."""
    year_id = request.GET.get("year")
    term = request.GET.get("term")
    if year_id:
        if not year_id.isdecimal() or len(year_id) > 18:
            raise Http404
        records = records.filter(**{year_field: year_id})
    if term:
        records = records.filter(term=None if term == "unassigned" else parse_term(term))
    return records, {
        "filter_years": AcademicYear.objects.all(),
        "term_choices": AcademicTerm.choices,
        "filter_year": int(year_id) if year_id else None,
        "filter_term": term,
    }
