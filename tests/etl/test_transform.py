import pytest

from src.etl.domain import Observation
from src.etl.extract import GhoRecord
from src.etl.transform import GhoTransformer, RejectedRecord


def test_maps_full_record():
    record: GhoRecord = {
        "IndicatorCode": "HIV_0000000026",
        "SpatialDim": "URY",
        "TimeDim": 2020,
        "Dim1": "Male",
        "NumericValue": 580.0,
        "Value": "580 [<500 - 660]",
        "Low": 500.0,
        "High": 660.0,
    }
    assert GhoTransformer().transform(record) == Observation(
        indicator_code="HIV_0000000026",
        country_code="URY",
        year=2020,
        dimension="Male",
        numeric_value=580.0,
        value_text="580 [<500 - 660]",
        low=500.0,
        high=660.0,
    )


def test_missing_numeric_value_is_none_and_dimension_defaults_to_empty():
    record: GhoRecord = {
        "IndicatorCode": "MALARIA_EST_CASES",
        "SpatialDim": "AGO",
        "TimeDim": 2019,
        "Dim1": None,
        "NumericValue": None,
        "Value": "No data",
    }
    observation = GhoTransformer().transform(record)
    assert observation is not None
    assert observation.numeric_value is None
    assert observation.dimension == ""


def test_records_without_country_year_or_indicator_are_rejected():
    transformer = GhoTransformer()
    with pytest.raises(RejectedRecord):
        transformer.transform({"IndicatorCode": "X", "TimeDim": 2020})
    with pytest.raises(RejectedRecord):
        transformer.transform({"IndicatorCode": "X", "SpatialDim": "ESP"})
    with pytest.raises(RejectedRecord):
        transformer.transform({"SpatialDim": "ESP", "TimeDim": 2020})


def test_keeps_provenance_fields():
    record: GhoRecord = {
        "IndicatorCode": "HEPATITIS_HCV_INFECTIONS_NEW_NUM",
        "SpatialDim": "AFR",
        "SpatialDimType": "REGION",
        "TimeDim": 2015,
        "Dim1Type": "DATANATURE",
        "Dim1": "DATANATURE_MODELLED",
        "DataSourceDim": "DATASOURCE_GLOBAL_HEPA_REPORT_2026",
        "NumericValue": 199914.0,
        "Value": "199 914 [108 551-322 931]",
        "Comments": "Source: WHO modelled estimates",
        "Date": "2026-10-06T17:21:51.29+02:00",
    }
    observation = GhoTransformer().transform(record)
    assert observation is not None
    assert observation.dimension_type == "DATANATURE"
    assert observation.spatial_type == "REGION"
    assert observation.data_source == "DATASOURCE_GLOBAL_HEPA_REPORT_2026"
    assert observation.comments == "Source: WHO modelled estimates"
    assert observation.source_updated is not None
    assert observation.source_updated.year == 2026


def test_second_breakdown_is_kept_so_rows_do_not_collide():
    record: GhoRecord = {
        "IndicatorCode": "X",
        "SpatialDim": "URY",
        "TimeDim": 2020,
        "Dim1Type": "SEX",
        "Dim1": "SEX_MLE",
        "Dim2Type": "AGEGROUP",
        "Dim2": "AGEGROUP_YEARS15-24",
        "Dim3": None,
    }
    observation = GhoTransformer().transform(record)
    assert observation is not None
    assert observation.dimension == "SEX_MLE/AGEGROUP_YEARS15-24"
    assert observation.dimension_type == "SEX/AGEGROUP"


def test_missing_provenance_is_none():
    observation = GhoTransformer().transform(
        {"IndicatorCode": "X", "SpatialDim": "URY", "TimeDim": 2020}
    )
    assert observation is not None
    assert observation.dimension_type is None
    assert observation.data_source is None
    assert observation.comments is None
    assert observation.source_updated is None


def _base(**overrides: object) -> GhoRecord:
    record: GhoRecord = {"IndicatorCode": "X", "SpatialDim": "URY", "TimeDim": 2020}
    return {**record, **overrides}  # type: ignore[typeddict-item]


@pytest.mark.parametrize(
    ("record", "reason"),
    [
        (_base(SpatialDim=None), "missing indicator or country"),
        (_base(SpatialDim="  "), "missing indicator or country"),
        (_base(TimeDim=None), "missing year"),
        (_base(TimeDim="abc"), "invalid year"),
        (_base(TimeDim=1850), "year out of range"),
        (_base(TimeDim=2400), "year out of range"),
        (_base(NumericValue="n/a"), "invalid number"),
        (_base(Low=700.0, High=500.0), "low above high"),
    ],
)
def test_unusable_records_are_rejected_with_a_reason(record, reason):
    with pytest.raises(RejectedRecord) as excinfo:
        GhoTransformer().transform(record)
    assert excinfo.value.reason == reason


def test_non_finite_numbers_become_none_and_text_is_trimmed():
    observation = GhoTransformer().transform(
        _base(NumericValue=float("nan"), Low=float("inf"), Value="  12  ", Dim1=" ")
    )
    assert observation.numeric_value is None
    assert observation.low is None
    assert observation.value_text == "12"
    assert observation.dimension == ""


def test_bad_date_becomes_none_and_keeps_the_row():
    observation = GhoTransformer().transform(_base(Date="not a date"))
    assert observation.source_updated is None
