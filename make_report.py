from pathlib import Path
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, KeepTogether

ROOT=Path(__file__).parent
OUT=ROOT/'outputs'
launch=pd.read_csv(OUT/'cleaned_delivered_since_launch.csv.gz')
delivered=pd.read_csv(OUT/'cleaned_delivered_all_weeks.csv.gz')
ledger=pd.read_csv(OUT/'store_night_cost_ledger.csv')
city=pd.read_csv(OUT/'city_net_gmv.csv',index_col=0)
city_night=pd.read_csv(OUT/'city_night_margin.csv')
exp=pd.read_csv(OUT/'experiment_readout.csv')
weekly=pd.read_csv(OUT/'experiment_weekly.csv')
checks=pd.read_csv(OUT/'randomisation_checks.csv')

night=launch[launch.is_night]
day=launch[~launch.is_night]
night_share=100*len(night)/len(launch)
night_aov=night.gmv.mean(); day_aov=day.gmv.mean()
night_ontime=100*night.on_time.mean(); day_ontime=100*day.on_time.mean()
night_refund=100*night.refunded_gmv.sum()/night.gmv.sum()
day_refund=100*day.refunded_gmv.sum()/day.gmv.sum()
night_repeat=100*(night.groupby('customer_id').size().ge(2).mean())
fixed=ledger.fixed_cost.sum()
cm_n=(night.net_revenue.sum()-night.rider_cost.sum()-night.packaging_cost.sum()-fixed)/len(night)
cm_d=(day.net_revenue.sum()-day.rider_cost.sum()-day.packaging_cost.sum())/len(day)
control=float(exp.loc[exp.metric.eq('Night orders per assigned user'),'control_mean'].iloc[0])
free=float(exp.loc[exp.metric.eq('Night orders per assigned user'),'free_delivery_mean'].iloc[0])
lift=(free/control-1)*100
primary=exp.loc[exp.metric.eq('Night orders per assigned user')].iloc[0]
margin=exp.loc[exp.metric.eq('Night variable contribution per assigned user')].iloc[0]
margin_full=exp.loc[exp.metric.eq('Night fully loaded contribution per assigned user')].iloc[0]
worst=city_night.iloc[0]

pdfmetrics.registerFont(TTFont('DejaVu','/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'))
pdfmetrics.registerFont(TTFont('DejaVu-Bold','/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'))
styles=getSampleStyleSheet()
styles.add(ParagraphStyle(name='BodyDV',fontName='DejaVu',fontSize=8.2,leading=11,spaceAfter=4))
styles.add(ParagraphStyle(name='SmallDV',fontName='DejaVu',fontSize=6.8,leading=8.4))
styles.add(ParagraphStyle(name='TinyDV',fontName='DejaVu',fontSize=6.2,leading=7.3))
styles.add(ParagraphStyle(name='H1DV',fontName='DejaVu-Bold',fontSize=19,leading=22,spaceAfter=5))
styles.add(ParagraphStyle(name='H2DV',fontName='DejaVu-Bold',fontSize=12,leading=14,spaceBefore=7,spaceAfter=5))
styles.add(ParagraphStyle(name='H3DV',fontName='DejaVu-Bold',fontSize=9.5,leading=11,spaceBefore=5,spaceAfter=3))
styles.add(ParagraphStyle(name='MemoDV',fontName='DejaVu',fontSize=8.1,leading=10.5,spaceAfter=5))

def P(s,style='BodyDV'): return Paragraph(str(s),styles[style])
def table(data,widths,header=True,fs=6.5):
    cell_style = ParagraphStyle(name=f'Cell{fs}', fontName='DejaVu', fontSize=fs, leading=fs+1.4)
    head_style = ParagraphStyle(name=f'Head{fs}', fontName='DejaVu-Bold', fontSize=fs, leading=fs+1.4, textColor=colors.white)
    wrapped = []
    for ri, row in enumerate(data):
        wrapped.append([Paragraph(str(cell), head_style if (header and ri == 0) else cell_style) for cell in row])
    t=Table(wrapped,colWidths=widths,repeatRows=1 if header else 0,hAlign='LEFT')
    commands=[('GRID',(0,0),(-1,-1),.3,colors.HexColor('#AAB4C0')),('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),4),('RIGHTPADDING',(0,0),(-1,-1),4),('TOPPADDING',(0,0),(-1,-1),4),('BOTTOMPADDING',(0,0),(-1,-1),4),('FONTNAME',(0,0),(-1,-1),'DejaVu'),('FONTSIZE',(0,0),(-1,-1),fs)]
    if header: commands += [('BACKGROUND',(0,0),(-1,0),colors.HexColor('#24364B')),('TEXTCOLOR',(0,0),(-1,0),colors.white),('FONTNAME',(0,0),(-1,0),'DejaVu-Bold')]
    t.setStyle(TableStyle(commands)); return t

story=[]
story += [P('ZIPPTO NIGHT OWL','H1DV'),P('Data Analyst (Gen AI) · Round 2 Business Analysis','H2DV'),P('Dataset v1.1 | 3 Aug–22 Nov 2026 | Launch: 28 Sep 2026 00:00 IST | Night: 00:00–03:59 IST','SmallDV'),P('Executive summary','H2DV'),P(f"After cleaning, <b>{len(delivered):,}</b> delivered orders remain across the 16-week dataset. Since launch there are <b>{len(launch):,}</b> delivered orders, including <b>{len(night):,} ({night_share:.2f}%)</b> night orders. Night AOV is ₹{night_aov:.2f} vs day ₹{day_aov:.2f}; on-time delivery is {night_ontime:.2f}% vs {day_ontime:.2f}%. Fully loaded contribution is <b>₹{cm_n:.2f}/night order</b> vs <b>₹{cm_d:.2f}/day order</b>. Do not scale blanket night free delivery until unit economics improve."),P('1. Data quality audit','H2DV')]

audit=[
['Issue','Before','After / fix'],
['Duplicate events','340,249 raw rows','3,702 repeated (order_id,status) event rows removed; 336,547 remain before test exclusion. Prefer app row over legacy POS row. 1,133 are exact full-row duplicates.'],
['Mixed time zones','102,224 timestamps ending in Z; 238,025 naive timestamps','Convert UTC rows to IST (+05:30); naive app timestamps treated as IST. All night/day classification happens after conversion.'],
['City spellings','13 raw labels; 102,359 rows use non-canonical aliases','Trim spaces and normalize Bombay/Mumbai, Bangalore/BLR/Bengaluru, Gurgaon/Gurugram and Hyd/Hyderabad to four canonical cities. Post-dedup/test city counts: Bengaluru 113,433; Mumbai 102,716; Gurugram 60,086; Hyderabad 59,412.'],
['Test orders','917 raw rows flagged is_test','900 unique rows after deduplication removed. Raw test rows: 886 delivered and 31 cancelled.'],
['Refund rows','10,128 raw REFUNDED rows','123 duplicate refund events removed; 10,005 unique negative refund rows retained and linked to delivered parent orders (10,005/10,005).'],
['Delivered orders','321,328 raw DELIVERED rows','316,981 after duplicate removal and test exclusion.'],
['Cleaned status totals','—','316,981 DELIVERED; 10,005 REFUNDED; 8,661 CANCELLED.']]
story.append(table(audit,[27*mm,40*mm,107*mm],fs=6.2))
story.append(P('<b>Raw city alias counts:</b> Bombay 15,687; mumbai 15,577; bengaluru (trailing space) 11,624; Bangalore 11,578; BLR 11,501; Gurgaon 9,228; gurugram 9,088; hyderabad (trailing space) 9,041; Hyd 9,035. All 102,224 UTC-stamped rows are from legacy_pos; all 238,025 naive timestamps are from app and are treated as IST.','SmallDV'))
story += [P('2. Twelve business questions — answer and query','H2DV'),P('All answers use cleaned delivered orders. The full executable SQL is in answers.sql; concise query logic is shown here.','SmallDV')]
q2='; '.join([f"{idx}: ₹{v:,.2f}" for idx,v in city['net_gmv'].items()])
answers=[
['# / question','Answer','Query / calculation'],
['1. Clean delivered orders',f'{len(delivered):,}','SELECT COUNT(*) FROM delivered;'],
['2. Net GMV by city (ranked)',q2,'SELECT city_norm, SUM(net_gmv) FROM launch GROUP BY 1 ORDER BY 2 DESC;'],
['3. Night share',f'{night_share:.2f}%','100 × COUNT(*) FILTER (WHERE is_night) / COUNT(*)'],
['4. AOV night / day',f'₹{night_aov:.2f} / ₹{day_aov:.2f}','AVG(gmv) GROUP BY is_night'],
['5. On-time night / day',f'{night_ontime:.2f}% / {day_ontime:.2f}%','100 × AVG(on_time) GROUP BY is_night'],
['6. CM/order night / day',f'₹{cm_n:.2f} / ₹{cm_d:.2f}','(net_revenue − rider − packaging − allocated store-night cost) / orders'],
['7. Worst city night CM',f"{worst.city}: ₹{worst.contribution_margin_per_night_order:.2f}",'City-level night CM; ORDER BY margin ASC LIMIT 1'],
['8. Night repeat rate',f'{night_repeat:.2f}%','Customers with ≥2 night orders / customers with ≥1 night order'],
['9. Refund rate night / day',f'{night_refund:.2f}% / {day_refund:.2f}%','100 × SUM(refunded_gmv) / SUM(gmv), grouped by is_night'],
['10. Duplicate rows removed','3,702','Raw rows − distinct (order_id,status) events'],
['11. Raw UTC timestamp rows','102,224',"COUNT(*) WHERE created_at ends with 'Z'"],
['12. Night orders / assigned user',f'Control {control:.4f}; free {free:.4f}; lift {lift:.2f}%','AVG(night_orders) per assigned customer; (free/control − 1) × 100']]
story.append(table(answers,[37*mm,55*mm,82*mm],fs=6.2))

story += [PageBreak(),P('3. Unit economics','H2DV'),P('Net revenue follows cost_sheet.json exactly: 22% × (GMV − discount) + delivery fee. Rider cost is joined by IST order hour; packaging is ₹7/order. Night store overhead is ₹2,300 per night-enabled store per calendar night. The ledger contains 16 night-enabled stores × 56 launch dates = 896 store-nights and ₹2,060,800 total fixed cost. Zero-order store-nights = 0. The complete fixed cost is included in night contribution margin; day margin excludes night-store overhead. Refunds are linked and reported separately for Q9, not deducted a second time from the supplied net-revenue formula.'),P('Night contribution margin by city','H3DV')]
cmdata=[['City','Night orders','Night store cost','CM / night order']]
for _,r in city_night.iterrows(): cmdata.append([r.city,f'{int(r.night_orders):,}',f"₹{r.night_store_cost:,.0f}",f"₹{r.contribution_margin_per_night_order:.2f}"])
story.append(table(cmdata,[42*mm,38*mm,45*mm,49*mm],fs=7))
story += [P('Contribution margin by hour band','H3DV')]
hour=pd.read_csv(OUT/'hour_band_economics.csv')
hdata=[['Hour band','Orders','GMV','Fully loaded CM/order']]
for _,r in hour.iterrows(): hdata.append([r.hour_band,f'{int(r.orders):,}',f"₹{r.gmv:,.0f}",f"₹{r.contribution_margin_per_order:.2f}"])
story.append(table(hdata,[47*mm,30*mm,50*mm,47*mm],fs=6.8))
story += [P('City × hour-band contribution margin','H3DV')]
city_hour=pd.read_csv(OUT/'city_hour_economics.csv')
chdata=[['City','Hour band','Orders','CM / order']]
for _,r in city_hour.iterrows(): chdata.append([r.city_norm,r.hour_band,f'{int(r.orders):,}',f"₹{r.contribution_margin_per_order:.2f}"])
story.append(table(chdata,[37*mm,65*mm,30*mm,42*mm],fs=6.0))
story += [P('4. Experiment readout','H2DV')]
pre=checks.iloc[0]; cityp=checks.iloc[1].p_value
story.append(P(f"Assignment was {int((pd.read_csv(ROOT/'data/experiment_assignment.csv').experiment_group=='free_delivery').sum()):,} free-delivery vs {int((pd.read_csv(ROOT/'data/experiment_assignment.csv').experiment_group=='control').sum()):,} control users. Pre-launch delivered orders/user were {pre.free_delivery_mean:.4f} vs {pre.control_mean:.4f} (Welch p={pre.p_value:.3f}); city allocation chi-square p={cityp:.3f}. These checks show no material imbalance on the observed baseline dimensions. Implementation check: all 15,754 treatment night orders had a ₹0 delivery fee, while all 13,589 control night orders had a positive fee."))
story.append(P(f"Primary intention-to-treat outcome (all 42,000 assigned users retained in the denominator, including zero-order users): free delivery generated {free:.4f} night orders per assigned user vs {control:.4f} in control, a {lift:.2f}% lift. Absolute difference {primary.absolute_difference_free_minus_control:.4f}; 95% CI [{primary.ci95_low:.4f}, {primary.ci95_high:.4f}], Welch p={primary.p_value:.2g}."))
conv=exp.loc[exp.metric.eq('Night delivered-order conversion')].iloc[0]
allconv=exp.loc[exp.metric.eq('Any delivered-order conversion')].iloc[0]
aov=exp.loc[exp.metric.eq('Night AOV per delivered night order')].iloc[0]
allfreq=exp.loc[exp.metric.eq('All delivered orders per assigned user')].iloc[0]
story.append(P(f"Night delivered-order conversion: {conv.free_delivery_mean*100:.2f}% vs {conv.control_mean*100:.2f}% (95% CI for difference [{conv.ci95_low*100:.2f}, {conv.ci95_high*100:.2f}] percentage points; p={conv.p_value:.3f}). Any delivered-order conversion: {allconv.free_delivery_mean*100:.2f}% vs {allconv.control_mean*100:.2f}% (95% CI [{allconv.ci95_low*100:.2f}, {allconv.ci95_high*100:.2f}] pp; p={allconv.p_value:.3f}). All delivered orders per assigned user: {allfreq.free_delivery_mean:.4f} vs {allfreq.control_mean:.4f} (95% CI [{allfreq.ci95_low:.4f}, {allfreq.ci95_high:.4f}]; p={allfreq.p_value:.3g}). Night AOV: ₹{aov.free_delivery_mean:.2f} vs ₹{aov.control_mean:.2f} (95% CI [₹{aov.ci95_low:.2f}, ₹{aov.ci95_high:.2f}]; p={aov.p_value:.3f})."))
story.append(P(f"Night variable contribution per assigned user was ₹{margin.free_delivery_mean:.2f} vs ₹{margin.control_mean:.2f}; difference ₹{margin.absolute_difference_free_minus_control:.2f}, 95% CI [₹{margin.ci95_low:.2f}, ₹{margin.ci95_high:.2f}], p={margin.p_value:.2g}. This excludes fixed store overhead and is the more relevant incremental operating comparison. With store-night cost allocated to orders, fully loaded contribution per assigned user is ₹{margin_full.free_delivery_mean:.2f} vs ₹{margin_full.control_mean:.2f}; difference ₹{margin_full.absolute_difference_free_minus_control:.2f}, 95% CI [₹{margin_full.ci95_low:.2f}, ₹{margin_full.ci95_high:.2f}], p={margin_full.p_value:.2g}."))
story.append(P(f"Weekly frequency lift declined from {weekly.iloc[0].lift_pct:.1f}% in week 1 to {weekly.iloc[-1].lift_pct:.1f}% in week 8. This is consistent with novelty/decay, but only eight post-launch weeks are observed."))

story += [PageBreak(),P('5. CFO decision memo','H1DV'),P('<b>Decision: Do not scale blanket night free delivery yet.</b> Continue only as a targeted, controlled pilot with fully loaded contribution-margin guardrails.','MemoDV'),P(f"<b>Evidence 1 — Night demand is meaningful.</b> Night orders account for {night_share:.2f}% of since-launch delivered orders; {night_repeat:.2f}% of customers with a night order placed at least two night orders.",'MemoDV'),P(f"<b>Evidence 2 — Night economics are loss-making.</b> Fully loaded night contribution is ₹{cm_n:.2f}/order, compared with ₹{cm_d:.2f}/day order. Hyderabad is worst at ₹{worst.contribution_margin_per_night_order:.2f}/night order. Night AOV is lower than day AOV.",'MemoDV'),P(f"<b>Evidence 3 — Free delivery lifts frequency but weakens economics.</b> Night orders per assigned user increase {lift:.2f}% (95% CI for absolute difference {primary.ci95_low:.4f} to {primary.ci95_high:.4f}; p={primary.p_value:.2g}), but variable contribution per assigned user falls by ₹{abs(margin.absolute_difference_free_minus_control):.2f}. Weekly lift fades to near zero in the final week.",'MemoDV'),P('<b>Actions.</b> (1) Replace blanket free delivery with targeted minimum-basket offers. (2) Prioritise Hyderabad and Gurugram night staffing/rider economics. (3) Keep a holdout for another 4–6 weeks; scale only when fully loaded night contribution turns positive.','MemoDV'),P('<b>Risks.</b> Only eight post-launch weeks are observed, limiting longer-term retention and seasonality conclusions. Delivered-order incidence is a proxy for conversion because impression/exposure events are unavailable. Secondary outcome p-values are exploratory and are not adjusted for multiple comparisons. The assignment file records a date but no assignment time; the analysis assumes assignment was effective from launch start, so order timing relative to assignment on 28 Sep cannot be verified. Other overheads and capacity spillovers may be missing. Randomisation checks cannot rule out every source of bias.','MemoDV'),PageBreak(),P('6. AI judgment and validation','H2DV'),P('AI helped draft Python, SQL and statistical-test scaffolding. I validated row counts at each cleaning stage, reconciled refund parent IDs, checked assignment totals and recomputed the final KPIs. One initial AI calculation deducted refunded GMV from the gross-margin base. I checked the supplied cost_sheet.json and corrected it to the stated formula: 22% × (GMV − discount) + delivery fee, while reporting refunds separately for the refund-rate question. AI output was treated as a draft, not evidence.'),P('7. Bonus insight','H2DV')]
# Day-order cross-behaviour, descriptive only.
night_ids=set(night.customer_id)
day_counts=day.groupby('customer_id').size()
all_assigned=pd.read_csv(ROOT/'data/experiment_assignment.csv')[['customer_id']].drop_duplicates()
all_assigned['had_night']=all_assigned.customer_id.isin(night_ids)
all_assigned['day_orders']=all_assigned.customer_id.map(day_counts).fillna(0)
mean_n=all_assigned.loc[all_assigned.had_night,'day_orders'].mean()
mean_non=all_assigned.loc[~all_assigned.had_night,'day_orders'].mean()
story.append(P(f'Customers with a night order averaged {mean_n:.3f} day orders vs {mean_non:.3f} for customers without a night order — essentially no difference. A four-week forecast is not claimed from only eight weekly observations.'))
story.append(Spacer(1,5))
story.append(P('Prepared from the supplied Zippto Night Owl v1.1 dataset. Reproducible code, SQL, dashboard and output tables are included in the repository.','SmallDV'))

SimpleDocTemplate(str(ROOT/'report.pdf'),pagesize=A4,rightMargin=12*mm,leftMargin=12*mm,topMargin=10*mm,bottomMargin=10*mm,title='Zippto Night Owl Business Analysis').build(story)
print('Wrote',ROOT/'report.pdf')
