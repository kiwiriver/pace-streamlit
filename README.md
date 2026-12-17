# PACE Validation Explorer

PACE-Streamlit is a lightweight, interactive scientific application for exploring satellite retrievals against AERONET reference measurements. The first example uses HARP2 FastMAPOL aerosol optical thickness at 550 nm (AOT550). It is a research visualization tool, not an official NASA data distribution service or a retrieval processor.

## About the project

This work is supported by the NASA PACE Team to facilitate the validation, exploration, and scientific evaluation of PACE polarimeter data products. The application provides interactive tools for investigating satellite retrieval performance, understanding spatial and temporal variability, and comparing satellite products with independent reference measurements.

**All results presented in this application are preliminary and subject to revision.** They are intended for scientific exploration and algorithm evaluation and should not be interpreted as officially validated NASA data products.

## Author and contact

**Developer and maintainer:** Meng Gao

**Contact:** [meng.gao@nasa.gov](mailto:meng.gao@nasa.gov)

## Acknowledgments

We gratefully acknowledge the NASA PACE Team for supporting this work.

We thank the AERONET team, site principal investigators, instrument operators, and supporting staff for establishing and maintaining the global observation network, calibrating instruments, and providing high-quality aerosol measurements to the scientific community.

Geographical boundaries are provided by Natural Earth.

## Resources

- [NASA PACE Mission](https://pace.gsfc.nasa.gov/)
- [AERONET](https://aeronet.gsfc.nasa.gov/)
- [FastMAPOL Algorithm Documentation](https://fastmapol.github.io/mapol-doc/)
- [NASA Ocean Color Data](https://oceancolor.gsfc.nasa.gov/)
- [Natural Earth](https://www.naturalearthdata.com/)

Authorship and acknowledgments do not establish copyright ownership or a software license. Formal software reuse terms are subject to applicable release review.

## Getting started

Use Python 3.12 (recommended) in an isolated environment. From the repository root:

```bash
python -m pip install -r requirements.txt
python -m streamlit run explorer/app.py
```

Open the local URL shown in the terminal (normally http://localhost:8501). The bundled dataset loads automatically when present. You can also upload a compatible CSV in the sidebar without changing the repository. The global maps use bundled offline Natural Earth 1:110m outlines (public-domain data; [Natural Earth](https://www.naturalearthdata.com/)).

For Streamlit Community Cloud, use `explorer/app.py` as the entry point and the root `requirements.txt` for dependencies.

## Explore the data

| View | Features |
| --- | --- |
| Overview | Global station maps of reference, retrieval, signed bias and RMSD; linear or logarithmic scatter; station ranking; coverage sensitivity; filtered CSV export. |
| Temporal | Daily, weekly, monthly or yearly statistics; time slider and global map; mean reference and retrieval, bias, RMSD and sampling counts. |
| Station | Search AERONET stations, inspect validation statistics and matched time series, plot signed differences and export station matchups. |

The sidebar controls the dataset, surface, UTC date range, minimum spatial coverage and available advanced screening variables. Station search focuses a site without filtering the overall population. Global maps use full-width rectangular longitude/latitude axes by default; switch to a 2 × 2 layout when desired. Click a map station or scatter point to focus its site, or use box/lasso tools on either plot to highlight matchups. Ranked selections highlight whole stations. The scatter starts on logarithmic axes (nonpositive pairs are omitted from the scatter only). Station search is always available. The default minimum spatial coverage is 50% when coverage is available, and count thresholds use integer inputs.

## Multi-product investigation

Select one or more products in **Products**. The **Primary product** controls maps, station ranking, single temporal charts, and best/worst RGB rankings. Linked scatter plots display all selected products side by side or stacked, with independent logarithmic/linear controls and statistics. Selecting a matchup highlights the same exact observation in the other plots and opens one RGB viewer with all available selected-product values, including a retained/excluded/unavailable status. The overview and station tables and filtered multi-product downloads contain one row per matchup. The optional cross-product diagnostics plot uses only linked rows with both screened values available.

**Independent** screens each product separately; **Common** requires each selected product to have a valid reference/retrieval pair and pass all active screening rules at the same matchup. These rules apply to each product’s own diagnostics. A positive coverage threshold excludes products lacking coverage information; choose zero to inspect them. This is common matchup support, not proof of common pixels. Never pool different products into a single bias or RMSD. The editable SSA display range defaults to 0.6–1.0 for scatter axes and SSA reference/retrieval map colors. Enable **Apply SSA range as screening** to require both measurements to lie inside the range; otherwise it is only a display setting and does not affect counts/statistics.

## Example dataset

`explorer/data/mapol_harp2_v5_aeronet_box21_dt180m_test01_202608_aot550.csv`

| Field | Description |
| --- | --- |
| Instrument / algorithm | HARP2 / FastMAPOL |
| Product | AOT550 |
| Reference | AERONET |
| Observation period | August 2026 |
| Spatial neighborhood | 21 × 21 pixels (up to 441 candidate pixels) |
| Temporal tolerance | ±180 minutes (six-hour total window) |
| Labels | v5, test01 (experiment identifiers, not a certification of an official release) |

The file contains 4,547 retained matchups from 404 sites. It contains matchup averages, not individual satellite pixels or the complete AERONET observation record. Results describe the supplied sample and screening choices, not all possible satellite observations.

### Data format

Add reviewed compact CSV files to `explorer/data/`, or set `MAPOL_DATA_DIR` to an absolute directory containing them. The application discovers `*.csv` files automatically. Use one validation experiment family per file. The recommended wide-format CSV contains one row per exact matchup, with shared station/time/location metadata and paired columns `aod550_ref`, `aod550_sat`, `ssa550_ref`, `ssa550_sat`, `aaod550_ref`, `aaod550_sat`. Include `matchup_id` and `experiment` where available. Pixel-level `chi2`, `nv_ref`, `nv_dolp`, `i`, and `j` are shared, unprefixed columns and appear once per matchup in tables and exports. Legacy product-prefixed chi-square and measurement counts are accepted if their nonmissing values agree; missing values are coalesced and conflicting values raise an input error. Product-specific diagnostics such as `aod550_valid_pixel_fraction` retain their prefix; an explicit blank product-specific diagnostic is not replaced by a shared value. Missing product pairs remain blank. Existing single-product and long-format CSVs (one row per product, `product`, `reference`, `satellite`) remain supported. Legacy long CSVs without IDs link only unambiguous identical station/time/surface/coordinate and available granule/index metadata; ambiguous repeated rows stay independent. Land and ocean can share a file with the `surface` column. Upload the same format using **Data source → Upload CSV**. Uploaded data are parsed in session memory, not written to disk or GitHub; on a hosted app the CSV is sent to the Streamlit server. GIBS receives only the selected location/date/layer for RGB imagery. Check permissions before uploading nonpublic data.

Suggested naming convention:

```text
<algorithm>_<instrument>_<version>_<reference>_box<N>_dt<M>m_<test>_<YYYYMM>_<product>.csv
```

Here `N` is the spatial window width in pixels and `M` is the one-sided temporal tolerance in minutes.

| Required column | Meaning |
| --- | --- |
| `station` | Reference site identifier |
| `latitude`, `longitude` | Coordinates in decimal degrees |
| `time` | Matchup timestamp in UTC, preferably ISO 8601 |
| `reference` | Reference measurement (AERONET for the example) |
| `satellite` | Corresponding satellite retrieval in the same units |

Optional columns: `product`, `surface`, `reference_aod550`, `valid_pixel_fraction` (0–1), `n_pixels`, `n_pixels_available`, `n_reference`, `chi2`, `nv_ref`, `nv_dolp`, `country`, `city`, `meets_requirement`, `i`, `j`, and `granule`. The optional indices are the original granule row/column indices as supplied, not indices generated from latitude/longitude. Granule identifiers should be names only, without internal paths. The Overview matchup table and Station table display available chi-square, REF/DoLP counts and granule indices. Enable **Show city and country with stations** to use supplied city/country or fill missing fields using the offline GeoNames gazetteer (via geonamescache). The nearest populated locality within 100 km supplies approximate city and country; this is not a country-border lookup and can be wrong near borders or at sea. No geocoding service receives coordinates. Station identifiers stay unchanged for selection and statistics. Missing optional diagnostics are not fabricated.

To produce a compact file from a compatible matchup CSV:

```bash
python compact_csv.py input.csv explorer/data/example_aot550.csv
```

Review release permissions and contents before sharing data. Do not include credentials, internal paths, restricted data or full processing provenance. Other CSVs are ignored by default; add an explicit allowlist entry in `explorer/data/.gitignore` only for reviewed datasets intended for distribution.

## Scientific conventions

- Bias is the mean of retrieval minus reference; RMSD is the square root of the mean squared difference. Statistics are matchup-weighted.
- Spatial coverage is 100 × valid satellite pixels / available pixels, or 100 × the provided valid pixel fraction. Missing coverage is excluded when a positive minimum is selected; datasets without coverage start at 0% with the slider disabled. Coverage screening filters existing matchup averages; it does not recompute pixel averages.
- Coverage sensitivity varies the minimum coverage threshold while holding other screening rules fixed, reporting bias, RMSD and the retained matchup fraction.
- Station coordinates use mean latitude and circular mean longitude. Reference and retrieval maps share a scale; bias uses a symmetric scale. Colors clip at the 98th percentile, and temporal map scales stay fixed across time bins.
- Temporal statistics can change because of geographical sampling, not just retrieval behavior. Station time series show matched measurements only.

## Contributing

Issues and pull requests are welcome, especially improvements to scientific visualization, accessibility, data handling, reproducibility and documentation. Describe the scientific motivation and expected behavior, include a small reproducible example when possible, and keep changes focused. For new datasets, document source, units, matchup configuration, screening and release permissions. Do not attach restricted or provenance-rich files to issues.

| Path | Responsibility |
| --- | --- |
| `explorer/app.py` | Interface, screening and interactive selection |
| `explorer/data.py` | CSV discovery, normalization and filtering |
| `explorer/metrics.py` | Validation and temporal statistics |
| `explorer/plots.py` | Plotly visualizations |
| `explorer/selection.py` | Map and scatter selection decoding |
| `compact_csv.py` | Compact dataset preparation |
| `tests/` | Regression and unit tests |

Run the tests from the repository root before submitting a change:

```bash
python -m unittest discover -s tests -v
```

For interface changes, also run the app locally and check station search, scatter selection, date and coverage filters, and temporal plots. Preserve the scientific definitions above or explain and test any proposed change. Cite the relevant data providers and scientific publications when using results in research.

## Matchup RGB viewer (NASA GIBS)

The **Matchup RGB** panel sits beside the Overview scatter and Station time series,
and below the Temporal map. Click a scatter point or an observation in the
station time series/table to inspect that individual matchup. Clicking an
aggregated map station instead opens its available matchup list. Box/lasso and
station ranking can supply a review queue. Choose Previous/Next or a timestamp
from the matchup dropdown. The independent **Review population** dropdown also
offers best/worst individual absolute error and a configurable percentage (5%
by default; ceil of the screened population, ordered by absolute error, then
UTC, station and row ID). No validation screening or statistic is altered.

The viewer requests public daily browse imagery from NASA GIBS using WMS 1.1.1,
EPSG:4326. OCI is the default; HARP2, SPEXone, NOAA-20 VIIRS and Aqua MODIS
are selectable where available. The default regional scene reproduces the
3° longitude × 2° latitude Worldview extent; other presets approximate
25, 100 or 1000 km on a side. At the antimeridian the WMS request is split and
stitched; polar bounds are clipped to valid latitudes. The red marker is the
station location. An optional orange outline is an explicitly approximate
square geographic window (25 km default when enabled), **not** a retrieval
pixel footprint. The date is the UTC matchup date; daily browse imagery may
include overlapping passes and is not proof of exact granule alignment.
The Worldview link retains the original matchup timestamp and selected extent.

The panel loads only for an active review population, caches up to 100 images
in memory for 24 hours, and supports downloading a PNG with overlays. Disable
**Load RGB imagery** to browse links without network requests. If an image is
unavailable, change the layer/date, retry, or open Worldview directly; there
is no automatic substitution of a different date. GIBS service access requires
outbound HTTPS from the Streamlit server. Only selected coordinates, dates and
layer IDs are sent to GIBS; full matchup CSVs and statistics stay local.
No credential is needed for the public imagery service. See
[NASA GIBS Python usage](https://nasa-gibs.github.io/gibs-api-docs/python-usage/).
Imagery is provided by NASA GIBS, part of ESDIS.

The configuration is in `explorer/imagery/config.json`. No additional
matchup CSV column is required. Current limitations: WMS snapshots rather than
continuous tile-map pan/zoom; no exact-granule RGB matching, automatic review
annotations, or multi-image comparison in this implementation.
