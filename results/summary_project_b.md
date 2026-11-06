# Project B: reproduced numbers

## Raw 2023 profile (3,224,723 rows)

| Finding | Rows | % |
|---|---|---|
| closed_date earlier than created_date | 4,313 | 0.134 |
| closed_date exactly equal to created_date (instant closure) | 62,611 | 1.942 |
| created_date at exactly 00:00:00.000 (time component missing) | 2,439 | 0.076 |
| status 'Closed' but closed_date null | 20,251 | 0.628 |
| status not 'Closed' but closed_date present | 6,875 | 0.213 |
| resolution_action_updated_date earlier than created_date | 72,731 | 2.255 |
| latitude/longitude null | 48,579 | 1.506 |
| incident_zip null | 38,520 | 1.195 |
| incident_zip not a 5-digit code | 3 | 0.0 |
| borough not one of the five boroughs | 5,994 | 0.186 |
| descriptor null while complaint_type present | 39,318 | 1.219 |
| status 'Closed' with no resolution_description | 20,475 | 0.635 |
| phone-number pattern inside resolution_description | 108,678 | 3.37 |
| email pattern inside resolution_description | 4,621 | 0.143 |
| rows identical to another except unique_key | 20,111 | |
| rows whose borough disagrees with their ZIP's dominant borough | 1,614 | |

## Detectors (Task 4)

| Problem | Family | Detection | False alarms on clean | Alerts on raw data | Rows/s | $ per 1M rows | Explain (0-4) |
|---|---|---|---|---|---|---|---|
| a. Renamed or dropped column | rule | 100.0% | 0/36 batches | 0/36 batches | 105,337,096 | 0.00 | 4.0 |
| a. Renamed or dropped column | stat | 100.0% | 0/36 batches | 0/36 batches | 31,176 | 0.00 | 4.0 |
| a. Renamed or dropped column | llm | 0.0% | 0/10 batches | - | 21,127 | 1.17 | - |
| b. Column type change (numbers arriving as strings) | rule | 100.0% | 0/36 batches | 0/36 batches | 26,996,772 | 0.00 | 4.0 |
| b. Column type change (numbers arriving as strings) | stat | 100.0% | 0/36 batches | 0/36 batches | 1,507,225 | 0.00 | 4.0 |
| b. Column type change (numbers arriving as strings) | llm | 60.0% | 0/10 batches | - | 21,849 | 1.10 | - |
| c. Date format switch partway through a batch | rule | 100.0% | 0/36 batches | 0/36 batches | 1,468,078 | 0.00 | 4.0 |
| c. Date format switch partway through a batch | stat | 100.0% | 0/36 batches | 0/36 batches | 251,878 | 0.00 | 4.0 |
| c. Date format switch partway through a batch | llm | 100.0% | 1/10 batches | - | 19,028 | 1.08 | - |
| d. Latitude and longitude swapped | rule | 100.0% | 0.000% rows | 0.000% rows | 23,546,250 | 0.00 | 4.0 |
| d. Latitude and longitude swapped | stat | 99.3% | 0.001% rows | 0.001% rows | 1,731,986 | 0.00 | 4.0 |
| d. Latitude and longitude swapped | llm | 97.5% | 0.000% rows | - | 35 | 215.19 | 3.0 |
| e. Exact duplicates | rule | 100.0% | 0.000% rows | 0.635% rows | 276,722 | 0.00 | 4.0 |
| e. Exact duplicates | stat | 100.0% | 0.000% rows | 0.000% rows | 298,090 | 0.00 | 4.0 |
| e. Exact duplicates | llm | 83.3% | 0.000% rows | - | 43 | 213.09 | 3.0 |
| f. Near-duplicates (same request, slightly altered timestamp or text) | rule | 100.0% | 0.562% rows | 0.587% rows | 107,351 | 0.00 | 4.0 |
| f. Near-duplicates (same request, slightly altered timestamp or text) | stat | 0.0% | 0.000% rows | 0.000% rows | 108,109 | 0.00 | - |
| f. Near-duplicates (same request, slightly altered timestamp or text) | llm | 88.3% | 1.670% rows | - | 28 | 285.45 | 3.0 |
| g. Null spike in one agency's records | rule | 100.0% | 36/36 batches | 36/36 batches | 168,059 | 0.00 | 4.0 |
| g. Null spike in one agency's records | stat | 100.0% | 28/36 batches | 28/36 batches | 551,075 | 0.00 | 4.0 |
| g. Null spike in one agency's records | llm | 20.0% | 3/10 batches | - | 21,127 | 1.18 | - |
| h. Closed date earlier than created date | rule | 100.0% | 0.000% rows | 0.101% rows | 1,341,364 | 0.00 | 4.0 |
| h. Closed date earlier than created date | stat | 86.7% | 0.000% rows | 0.021% rows | 1,277,981 | 0.00 | 4.0 |
| h. Closed date earlier than created date | llm | 100.0% | 0.000% rows | - | 43 | 209.74 | 3.0 |
| i. ZIP code inconsistent with borough | rule | 100.0% | 0.000% rows | 0.074% rows | 2,242,287 | 0.00 | 4.0 |
| i. ZIP code inconsistent with borough | stat | 97.7% | 0.000% rows | 0.001% rows | 1,704,659 | 0.00 | 4.0 |
| i. ZIP code inconsistent with borough | llm | 83.3% | 1.110% rows | - | 63 | 181.63 | 3.0 |
| j. Complaint Type inconsistent with Descriptor | rule | 100.0% | 2.249% rows | 2.278% rows | 2,095,559 | 0.00 | 4.0 |
| j. Complaint Type inconsistent with Descriptor | stat | 82.8% | 0.515% rows | 0.512% rows | 1,660,442 | 0.00 | 4.0 |
| j. Complaint Type inconsistent with Descriptor | llm | 75.8% | 0.000% rows | - | 70 | 164.90 | 3.0 |
| k. Resolution Description contradicting Status | rule | 39.9% | 7.814% rows | 7.814% rows | 133,326 | 0.00 | 4.0 |
| k. Resolution Description contradicting Status | stat | 79.0% | 0.074% rows | 0.074% rows | 594,323 | 0.00 | 4.0 |
| k. Resolution Description contradicting Status | llm | 81.7% | 0.000% rows | - | 45 | 201.05 | 3.0 |
| l. Personal data inside free-text fields | rule | 100.0% | 3.787% rows | 3.763% rows | 89,263 | 0.00 | 4.0 |
| l. Personal data inside free-text fields | stat | 100.0% | 0.177% rows | 0.176% rows | 705,144 | 0.00 | 4.0 |
| l. Personal data inside free-text fields | llm | 77.5% | 0.000% rows | - | 76 | 157.87 | 3.0 |

## Hybrid pipeline, LLM mode = off

```
{
 "mode": "off",
 "llm_confirm": [],
 "row_rate_per_problem": 0.005,
 "corrupted_batches": 12,
 "clean_batches": 12,
 "rows_processed": 119683,
 "detection": {
  "a": 1.0,
  "b": 1.0,
  "c": 1.0,
  "d": 0.8333,
  "e": 1.0,
  "f": 0.9444,
  "g": 1.0,
  "h": 0.9653,
  "i": 1.0,
  "j": 1.0,
  "k": 0.813,
  "l": 0.9962
 },
 "batches_quarantined": "5/12",
 "row_detection_in_published_batches": {
  "d": 1.0,
  "e": 1.0,
  "f": 0.994,
  "h": 1.0,
  "i": 1.0,
  "j": 1.0,
  "k": 0.7913,
  "l": 0.9935
 },
 "clean_batches_with_alert": {
  "a": 0,
  "b": 0,
  "c": 0,
  "d": 0,
  "e": 0,
  "f": 12,
  "g": 9,
  "h": 0,
  "i": 0,
  "j": 12,
  "k": 11,
  "l": 10
 },
 "false_alarm_row_rate_clean": 0.02579,
 "llm_rows_reviewed": 0,
 "llm_share_of_rows": 0.0,
 "llm_cost_usd": 0,
 "cost_per_m_rows_usd": 0.0,
 "local_rows_per_s": 54074
}
```

## Hybrid pipeline, LLM mode = confirm

```
{
 "mode": "confirm",
 "llm_confirm": [
  "j"
 ],
 "row_rate_per_problem": 0.005,
 "corrupted_batches": 12,
 "clean_batches": 12,
 "rows_processed": 119683,
 "detection": {
  "a": 1.0,
  "b": 1.0,
  "c": 1.0,
  "d": 0.8333,
  "e": 1.0,
  "f": 0.9444,
  "g": 1.0,
  "h": 0.9653,
  "i": 1.0,
  "j": 0.6692,
  "k": 0.813,
  "l": 0.9962
 },
 "batches_quarantined": "5/12",
 "row_detection_in_published_batches": {
  "d": 1.0,
  "e": 1.0,
  "f": 0.994,
  "h": 1.0,
  "i": 1.0,
  "j": 0.6444,
  "k": 0.7913,
  "l": 0.9935
 },
 "clean_batches_with_alert": {
  "a": 0,
  "b": 0,
  "c": 0,
  "d": 0,
  "e": 0,
  "f": 12,
  "g": 9,
  "h": 0,
  "i": 0,
  "j": 0,
  "k": 11,
  "l": 10
 },
 "false_alarm_row_rate_clean": 0.00774,
 "llm_rows_reviewed": 1010,
 "llm_share_of_rows": 0.00844,
 "llm_cost_usd": 0.17,
 "cost_per_m_rows_usd": 1.42,
 "local_rows_per_s": 52490
}
```

## Hybrid pipeline, LLM mode = confirm_all

```
{
 "mode": "confirm_all",
 "llm_confirm": [
  "j",
  "k",
  "l"
 ],
 "row_rate_per_problem": 0.005,
 "corrupted_batches": 12,
 "clean_batches": 12,
 "rows_processed": 119683,
 "detection": {
  "a": 1.0,
  "b": 1.0,
  "c": 1.0,
  "d": 0.8333,
  "e": 1.0,
  "f": 0.9444,
  "g": 1.0,
  "h": 0.9653,
  "i": 1.0,
  "j": 0.5236,
  "k": 0.5951,
  "l": 0.7417
 },
 "batches_quarantined": "5/12",
 "row_detection_in_published_batches": {
  "d": 1.0,
  "e": 1.0,
  "f": 0.994,
  "h": 1.0,
  "i": 1.0,
  "j": 0.5091,
  "k": 0.5805,
  "l": 0.7295
 },
 "clean_batches_with_alert": {
  "a": 0,
  "b": 0,
  "c": 0,
  "d": 0,
  "e": 0,
  "f": 12,
  "g": 9,
  "h": 0,
  "i": 0,
  "j": 0,
  "k": 9,
  "l": 0
 },
 "false_alarm_row_rate_clean": 0.00605,
 "llm_rows_reviewed": 1652,
 "llm_share_of_rows": 0.0138,
 "llm_cost_usd": 0.3257,
 "cost_per_m_rows_usd": 2.72,
 "local_rows_per_s": 52032
}
```
