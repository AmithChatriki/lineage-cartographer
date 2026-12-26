{# Tuva fills its seed tables from public storage, about 950 MB in all. Lineage
   needs their columns and not their rows, so the load does nothing. #}
{% macro duckdb__load_seed(uri, pattern, compression, headers, null_marker) %}
{% endmacro %}
