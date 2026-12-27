# Zippto Night Owl

Do midnight grocery orders pay, and does free delivery build a habit?
My entry for India AI Open, Round 2, Data Analyst (Build).

**Live dashboard:** https://zippto-night-owlgit-b7zdeusye97rmemwb3kxsf.streamlit.app/

**Report:** [Zippto_Night_Owl_Report.pdf](report/Zippto_Night_Owl_Report.pdf)
**CFO memo, 1 page:** [CFO_Memo.pdf](report/CFO_Memo.pdf)
**Notebook with every result:** [night_owl_analysis.ipynb](notebooks/night_owl_analysis.ipynb)

## The answer

- **Nights lose money, but the orders do not.** A night order earns ₹48.71 after rider and packaging. The night store costs ₹70.23 per order, so ₹21.52 is lost on each one. A day order earns ₹97.17.
- **Free delivery does not pay for itself.** It lifted night orders by 14.9% on average, but the effect faded from 37% to zero in 8 weeks. It needed 66%.
- **The habit is real, but flat.** 86% of night customers ordered again. They do not order more during the day.
- **What I would do:** charge everyone ₹25, and run 2 night stores instead of 4 in Gurugram and Hyderabad, then 3 instead of 4 in Bengaluru and Mumbai. On the same demand that turns a ₹6.3 lakh loss into a profit of about ₹1.5 lakh, then ₹4.0 lakh.

![Extra night orders from free delivery, week by week](report/charts/experiment.png)

## The 12 questions

| # | Question | Answer |
|---|---|---|
| 1 | How many delivered orders are there after cleaning (all 16 weeks)? | **316,981** |
| 2 | What is the net GMV (GMV minus refunds) by city since launch? Rank the cities. | **1. Bengaluru ₹32,123,772 (₹3.21 crore); 2. Mumbai ₹29,164,027 (₹2.92 crore); 3. Gurugram ₹17,017,373 (₹1.70 crore); 4. Hyderabad ₹16,815,853 (₹1.68 crore)** |
| 3 | What share of orders since launch are night orders (%)? | **16.89% (29,343 of 173,726)** |
| 4 | What is the average order value (GMV) of night orders and of day orders since launch? | **Night ₹475.08; Day ₹575.30** |
| 5 | What is the on-time % (delivered within the promised minutes) for night and for day orders since launch? | **Night 80.31%; Day 66.58%** |
| 6 | What is the contribution margin per order for night and for day orders since launch (including store-nights with no orders)? | **Night −₹21.52; Day +₹97.17** |
| 7 | Which city has the most negative contribution margin per night order? | **Hyderabad, −₹52.14 per night order** |
| 8 | Night repeat rate: of customers with at least one night order since launch, what % placed 2 or more? | **85.72% (7,687 of 8,968 customers)** |
| 9 | What is the refund rate (refunded GMV as % of GMV) for night and for day orders since launch? | **Night 2.72%; Day 1.81%** |
| 10 | How many duplicate order rows did you remove? | **3,702** |
| 11 | How many raw rows have timestamps stamped in UTC? | **102,224** |
| 12 | Experiment: how many night orders per assigned user did the free-delivery group and the control group place since launch, and what is the % lift? | **Free delivery 0.7467; control 0.6501; lift +14.85%** |

The query behind each answer is in [outputs/answer_table.md](outputs/answer_table.md).

## Where to find each part of the brief

| Part | Report | Code |
|---|---|---|
| M1 Data quality | Section 1 | [sql/01_clean.sql](sql/01_clean.sql), [analysis/data_quality.py](analysis/data_quality.py) |
| M2 Unit economics | Section 2 | [sql/02_order_margin.sql](sql/02_order_margin.sql), [sql/04_unit_economics.sql](sql/04_unit_economics.sql) |
| M3 The 12 questions | Section 3, appendix | [sql/03_twelve_questions.sql](sql/03_twelve_questions.sql) |
| M4 Experiment readout | Section 4 | [sql/05_experiment.sql](sql/05_experiment.sql), [analysis/experiment.py](analysis/experiment.py) |
| M5 Dashboard | Section 6 | [streamlit_app.py](streamlit_app.py), [dashboard/](dashboard) |
| M6 CFO memo | Section 7 | [report/CFO_Memo.pdf](report/CFO_Memo.pdf) |
| M7 AI judgment | Section 8 | [analysis/verify.py](analysis/verify.py) |
| Bonus | Section 9 | [sql/06_bonus.sql](sql/06_bonus.sql), [analysis/forecast.py](analysis/forecast.py), [dashboard/ask.py](dashboard/ask.py) |

## Run it yourself

Tested on Python 3.12 and 3.13.

```
pip install -r requirements-analysis.txt
python run_all.py              # rebuild every number from the raw files
python -m analysis.verify      # check the 12 answers with separate pandas code
streamlit run streamlit_app.py # open the dashboard
```

`requirements.txt` holds only what the dashboard needs.

## Folders

| Folder | What is in it |
|---|---|
| `data/raw` | The v1.1 dataset from the brief. `orders.csv` is gzipped to keep it small. |
| `data/clean` | Clean, delivered orders with the margin worked out for each one. The dashboard reads this. |
| `sql` | Cleaning, margin, the 12 questions, unit economics, experiment, bonus. Run in number order. |
| `analysis` | Data quality log, experiment statistics, forecast, and the independent check. |
| `outputs` | Every result as a CSV, plus the answer table with queries. |
| `dashboard` | Data access, charts, pages and the ask-the-data chat. |
| `notebooks` | The whole analysis in one notebook, already run. |
| `report` | The report, the memo and their charts. |

## Choices worth knowing

- **Duplicates are matched on `order_id`.** Only 1,133 of the 3,702 copies are exact. The rest differ in city spelling or were logged by both systems in different time zones.
- **UTC rows get +5:30 before anything else.** 1,547 orders were logged in both systems, and all of them match to the second after the shift.
- **A refund counts at the time of its order.** Refund rows are stamped 6 hours later, which would move every night refund into the day.
- **Night store cost comes from a calendar** of 16 stores and 56 nights, so an empty night would still be charged.
- **The experiment compares everyone who was assigned,** including people who never ordered at night.
- Dates in `customers.csv` and `experiment_assignment.csv` are read as either 28-09-2026 or 2026-09-28.

## Optional: a language model in the chat

The ask-the-data page works without any key. It uses plain rules, shows the SQL, and lists any word it did not use. To let a language model answer what the rules cannot read, add these to the app's secrets. Any OpenAI-style endpoint works.

```
LLM_API_KEY = "your key"
LLM_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
LLM_MODEL = "gemini-3.8-flash"
```

Only single read-only SELECT queries are run, and the database cannot reach files or the network.

## AI use and credits

How AI was used here, how its work was checked and one place it was wrong are in section 8 of the [report](report/Zippto_Night_Owl_Report.pdf).

The dataset belongs to the organisers of India AI Open. The dashboard font is Anek Latin (SIL Open Font License, see `static/`).
