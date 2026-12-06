# Hotel arrival data and model

## Staff planning at 1, 3 and 7 days

In **Staff planning**, choose the same hotel and arrival date for all three forecasts. At the end of each planning evening, a booking is visible only if it already existed and had not yet been canceled. Full ledgers use a separate gradient-boosted tree classifier for each horizon, using the hotel, lead time, previous cancellations, arrival month and weekday, market segment, distribution channel and customer type. Historical replays assume the commercial fields had their recorded values at booking; this dataset does not track changes to those fields.

For a complete property ledger, the optional total adds expected arrivals from bookings yet to be made. This allowance uses historical late-booking arrivals for the reference hotel, month and weekday, with sparse groups pulled towards the hotel's weekday average. Disable it for partial imports. Segment filters automatically disable it. The result counts arriving reservations; it does not give guest counts, check-in times or a required number of employees.

For a live snapshot, add `as_of_date` to the basic snapshot header below. Use one observation evening per file, with arrival dates 1, 3 or 7 days later. Each date supports only its recorded horizon. Without the commercial fields, the planner uses a logistic model trained for that horizon. An undated legacy snapshot supports its original one-day horizon.

Training uses outcomes resolved before 25 May 2017. [Backtest results](staff-evaluation.json) cover both hotels and all 92 arrival dates from June through August, with the same late-booking allowance for both models. Total-arrival mean absolute error for 1, 3 and 7 days was respectively **2.10, 3.32 and 3.92 reservations per hotel-day**, compared with **2.15, 3.39 and 3.89** for the logistic comparison. These results describe the reference hotels. Rebuild the three models with `python tools/train_staff_planner.py PATH_TO_ORIGINAL_ZIP`.

The reference data are the two original booking files published by Nuno Antonio, Ana de Almeida and Luis Nunes in *Hotel booking demand datasets* (Data in Brief, 2019). H1 contains 40,060 resort-hotel bookings and H2 contains 79,330 city-hotel bookings. Expected arrivals span July 2015 through August 2017. The authors removed customer and hotel identifiers. [Article and data dictionary](https://pmc.ncbi.nlm.nih.gov/articles/PMC6297060/) · [Original CSV archive](https://ars.els-cdn.com/content/image/1-s2.0-S2352340918315191-mmc2.zip)

## Upload a snapshot

Each line represents one booking that existed and was still active at the end of the day before its arrival date. Only include bookings created before arrival day. Exclude cancellations already known by the end of the previous day. Future cancellations and no-shows stay in the snapshot. A row is one booking even if several guests are travelling. Different bookings can share all the input values.

| Column | Value |
| --- | --- |
| hotel | `City Hotel` or `Resort Hotel` |
| arrival_date | Expected arrival date, YYYY-MM-DD |
| lead_time | Days from booking creation to arrival, integer at least 1 |
| previous_cancellations | Number of earlier cancelled bookings, integer at least 0 |
| actual_arrival | Optional historical outcome, 1 for an arrival, 0 for a cancellation or no-show. Omit the column or leave cells empty for a live snapshot. |

[demo.csv](demo.csv) includes all 656 eligible records for both source hotels from August 7–13, 2017. The [full evaluation CSV](../web/evaluation-2017.csv) contains all 9,357 eligible bookings from June 1 through August 31, 2017, including that week. Both are previous-evening extracts derived from the original study by Antonio, de Almeida and Nunes ([original article](https://doi.org/10.1016/j.dib.2018.11.126), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). Actual outcomes are included for historical replay. For a new upload, the service can only total the records supplied. An absent hotel or missing day does not establish that zero bookings existed. If even one outcome is missing within a hotel-day, the actual total for that group is unknown.

## How to read the forecast

### Historical booking ledger

[Summer booking history](../web/operations-summer.csv) contains **all 15,885 reservations** with scheduled arrivals from June 1 through August 31, 2017. The original archive contributes 10,655 city and 5,230 resort records. The extract keeps repeated, identical-looking rows because each source row represents a booking. The training script also rebuilds this ledger from the checksum-verified publication archive.

For a short upload exercise, download the [classroom example CSV](../web/classroom-example.csv). It contains every row in this ledger with market segment `Corporate` and scheduled arrival from 4 through 6 June 2017 inclusive. All ten source columns are preserved. There are 16 bookings (eight at each hotel), with 13 check-outs, one cancellation and two no-shows.

The history CSV keeps the four snapshot input columns and adds the six required columns below. Historical `lead_time` can be zero for a booking made on its arrival date. The importer derives `actual_arrival` from status and checks any supplied label against it.

| Column | Value |
| --- | --- |
| status | Final status, one of `Check-Out`, `Canceled`, `No-Show` |
| status_date | Date the final status was recorded, YYYY-MM-DD |
| adr | Finite numeric average daily rate for this booking, in euros in the published data |
| market_segment | Market segment, such as `Online TA` |
| distribution_channel | Booking channel, such as `TA/TO` |
| customer_type | Customer type, such as `Transient` |

Ledger cancellation and no-show counts use separate final statuses. Combined non-arrival rate divides their sum by every selected booking. The complete summer has 6,141 cancellations and 98 no-shows (39.28% combined). The displayed ADR averages recorded booking-level rates across all selected bookings, including cancellations. The filters use scheduled arrival dates and include both ends.

The previous-evening forecast includes bookings with a lead time of at least one day, excluding cancellations and no-shows recorded before arrival day. The summer history reconstructs 9,357 eligible bookings and 9,211 actual arrivals. Risk lists up to ten eligible records with the highest model-estimated probability of non-arrival. The booking number is the original CSV data row, starting at 1 after the header. Category fields used for historical comparisons never enter model inference.

### Forecast evaluation

The desk offers two single-property examples from the same week: [Lisbon](../web/city-week.csv) has 418 eligible bookings and [the Algarve](../web/resort-week.csv) has 238. Together they reproduce all 656 records of the original demo week. The summer example covers both properties. All three files are produced by the training script.

The frozen logistic regression scores each booking from its hotel, arrival month, lead time and prior cancellations. It uses the logarithm of one plus each count, and encodes month with a sine and cosine. Summing these probabilities estimates the number of arrivals among the uploaded bookings for each hotel-day. The baseline multiplies bookings by the frozen training arrival rate of that hotel. The model and baseline make their predictions before any actuals are revealed. The dataset was reconstructed from the original hotel-system extracts and records dates to the day. It does not provide exact intraday booking histories.

Training used 61,184 eligible bookings with both arrival and final outcome recorded before June 1, 2017. This excludes 367 late-finalized records from the training period to avoid using unresolved outcomes. June 1–August 31 was held out in full. Both hotels have eligible bookings on each of the 92 test dates. The average absolute errors below give one vote to each hotel-day and use unrounded daily estimates. [Full backtest](evaluation.json)

| Hotel | Days | Bookings | Actual arrivals | Model error in bookings/day | Hotel-average baseline error |
| --- | ---: | ---: | ---: | ---: | ---: |
| City | 92 | 6,274 | 6,178 | 0.833 | 1.180 |
| Resort | 92 | 3,083 | 3,033 | 0.611 | 0.655 |
| Both | 184 hotel-days | 9,357 | 9,211 | 0.722 | 0.917 |

A useful comparison for the demo is August 10 at the city hotel. There were 58 active bookings, the model estimated 56.94 arrivals and 57 arrived. For the resort hotel on August 9, 22 of 24 bookings arrived. The model estimated 23.73 and the hotel-average estimate of 23.57 was closer. The overall improvement is modest because most remaining bookings do arrive. Next-day walk-ins, bookings placed on arrival day, guest counts and staff capacity are outside this estimate.

## Reproduce the results

The running service only needs Python's standard library for inference and [model.json](model.json). Rebuilding uses Python 3.12, NumPy 1.26.4 and scikit-learn 1.4.2. Download the original CSV archive linked above. From the project root run:

```text
python tools/train_model.py /path/to/mmc2.zip
```

The script checks the published archive bytes against SHA-256 `6db57d635b9edec05f1cf9616ba6473e864909e4fc34819fa21cff58d518ee6a`, verifies both hotel row counts and the consistency of the outcome fields, and checks the exported coefficients against scikit-learn. It rebuilds the model, evaluation metrics and both CSV extracts. Reservation status and its date are used solely for reconstruction, training-label availability and evaluation. They are excluded from the feature vector.
