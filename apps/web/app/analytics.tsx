"use client";

import { ArrowDownRight, ArrowUpRight, ListFilter } from "lucide-react";
import { type ReactNode, useState } from "react";
import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, Pie, PieChart, ReferenceLine, ResponsiveContainer,
  Tooltip, XAxis, YAxis, type MouseHandlerDataParam,
} from "recharts";
import { currencyText, taxLabel, type Inclusion, type Point, type Snapshot } from "./domain";
import { Dialog, Empty, Status } from "./ui";

type Drill = (point: Point, context: string) => void;
type ChartProps = {snapshot: Snapshot; drill: Drill};
const palette = ["var(--plot-1)", "var(--plot-2)", "var(--plot-3)", "var(--plot-4)", "var(--plot-5)", "var(--plot-6)", "var(--plot-7)"];
const axisStyle = { fill: "var(--muted)", fontSize: 11 };
const compactNumber = new Intl.NumberFormat(undefined, {notation: "compact", maximumFractionDigits: 1});
const tickMoney = (value: number) => compactNumber.format(value);
const dateTicks = new Intl.DateTimeFormat(undefined, {month: "short", day: "numeric", timeZone: "UTC"});
const monthTicks = new Intl.DateTimeFormat(undefined, {month: "short", year: "numeric", timeZone: "UTC"});
const prettyDate = (date: string) => (date.length === 7 ? monthTicks : dateTicks).format(new Date(date));
const coordinates = (points: Point[]) => points.map(point => ({...point, coordinate: Number(point.amount)}));
const chartEntry = (points: Point[], state: MouseHandlerDataParam) =>
  state.activeTooltipIndex === undefined ? undefined : points[Number(state.activeTooltipIndex)];

function ChartPanel({title, caption, children, tools, className = ""}: {
  title: string; caption: string; children: ReactNode; tools?: ReactNode; className?: string;
}) {
  return <section className={`panel chart-panel ${className}`} aria-label={title}>
    <div className="panel-head"><div><h2>{title}</h2><p>{caption}</p></div>{tools}</div>
    {children}
  </section>;
}

function ChartEmpty({message}: {message: string}) {
  return <Empty title="No data for this view" message={message}/>;
}

function PointPicker({points, drill, label, date = false}: {points: Point[]; drill: Drill; label: string; date?: boolean}) {
  if (!points.some(point => point.receipt_ids.length)) return null;
  return <label className="chart-picker"><ListFilter size={14}/><span className="visually-hidden">{label}</span>
    <select aria-label={label} value="" onChange={event => {
      const point = points.find(candidate => candidate.label === event.target.value);
      if (point) drill(point, label);
    }}>
      <option value="">Explore receipts</option>
      {points.filter(point => point.receipt_ids.length).map(point =>
        <option key={point.label} value={point.label}>{date ? prettyDate(point.label) : point.label}</option>)}
    </select></label>;
}

function ExactHint({point, currency, date = false, detail}: {point?: Point; currency: string; date?: boolean; detail?: string}) {
  if (!point) return null;
  return <div className="chart-tooltip"><span>{date ? prettyDate(point.label) : point.label}</span>
    <strong>{currencyText(point.amount, currency)}</strong>
    <small>{point.receipt_ids.length} {point.receipt_ids.length === 1 ? "receipt" : "receipts"}{detail ? ` · ${detail}` : ""}</small></div>;
}

export function DashboardMetrics({snapshot, proof, drill, goInbox, more = false}: ChartProps & {proof: (kind: Inclusion) => void; goInbox: () => void; more?: boolean}) {
  const { dashboard, currency, totals, counts } = snapshot;
  const tax = dashboard.tax;
  const metrics: {title: string; value: string | number; note: string; action?: () => void}[] = [
    {title: "Verified net spending", value: currencyText(totals.verified, currency),
      note: "Purchases less verified refunds", action: () => proof("verified")},
    {title: "Known total tax", value: tax.known ? currencyText(tax.known.amount, currency) : "—",
      note: tax.eligible ? `${tax.covered} of ${tax.eligible} verified receipts covered` : "No verified receipts in scope",
      action: tax.known ? () => drill(tax.known!, "Known tax") : undefined},
    {title: "Receipts processed", value: dashboard.processed, note: "Finished processing in this scope", action: goInbox},
    {title: "Average expense", value: currencyText(dashboard.average, currency), note: "Verified purchases"},
    {title: "Largest expense", value: currencyText(dashboard.largest?.amount ?? null, currency),
      note: dashboard.largest?.label ?? "No verified purchases",
      action: dashboard.largest ? () => drill(dashboard.largest!, "Largest expense") : undefined},
    {title: "Requires review", value: dashboard.review, note: `${counts.fx_pending} pending historical FX`,
      action: counts.fx_pending ? () => proof("fx_pending") : goInbox},
    {title: "Excluded duplicates", value: counts.excluded, note: "Source records retained", action: () => proof("excluded")},
    {title: "Provisional amounts", value: currencyText(totals.provisional, currency),
      note: `${counts.provisional} converted · held for review`, action: () => proof("provisional")},
  ];
  const visible = (more ? [2, 3, 4, 6] : [0, 1, 5, 7]).map(index => metrics[index]);
  return <section className="financial-metrics" aria-label={more ? "Additional metrics" : "Canonical totals"}>
    {visible.map(({title, value, note, action}, index) => {
      const contents = <><span>{title}{action && <ArrowUpRight size={14}/>}</span><strong>{value}</strong><small title={note}>{note}</small></>;
      return action ? <button type="button" className="financial-metric" key={title} data-primary={!more && index === 0}
        aria-label={!more && index === 0 ? "View verified spending proof" : undefined} onClick={action}>{contents}</button> :
        <div className="financial-metric" key={title}>{contents}</div>;
    })}
  </section>;
}

export function TrendChart({snapshot, drill}: ChartProps) {
  const [monthly, setMonthly] = useState(false);
  const points = monthly ? snapshot.dashboard.monthly : snapshot.dashboard.trend;
  const title = monthly ? "Monthly expenditure" : "Spending trend";
  const data = coordinates(points).map(point => ({...point, time: Date.parse(point.label)}));
  return <ChartPanel title={title} caption={`Verified net spending · ${snapshot.currency}`}
    tools={<div className="segment" aria-label="Spending interval">
      <button aria-pressed={!monthly} onClick={() => setMonthly(false)}>Daily</button>
      <button aria-pressed={monthly} onClick={() => setMonthly(true)}>Monthly</button></div>}>
    {points.length ? <>
      <div className="chart-plot">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={data} margin={{top: 11, right: 24, left: 2, bottom: 0}} onClick={state => {
            const point = chartEntry(points, state); if (point) drill(point, title);
          }}>
            <CartesianGrid vertical={false} stroke="var(--line-light)"/>
            <XAxis type="number" dataKey="time" domain={["dataMin", "dataMax"]} minTickGap={26} tickCount={5}
              tickFormatter={value => (monthly ? monthTicks : dateTicks).format(value)}
              tick={axisStyle} tickLine={false} axisLine={false}/>
            <YAxis width={51} tickFormatter={tickMoney} tick={axisStyle} tickLine={false} axisLine={false}/>
            <ReferenceLine y={0} stroke="var(--line)"/>
            <Tooltip content={({active, payload}) => active ? <ExactHint point={payload?.[0]?.payload} currency={snapshot.currency} date/> : null}/>
            <Area dataKey="coordinate" type="linear" fill="var(--plot-fill)" fillOpacity={1} stroke={palette[0]}
              strokeWidth={2} isAnimationActive={false} dot={data.length < 12 ? {r: 3, fill: palette[0], strokeWidth: 0} : false}/>
          </AreaChart>
        </ResponsiveContainer>
      </div>
      <div className="chart-foot"><PointPicker label={title} points={points} drill={drill} date/></div>
    </> : <ChartEmpty message="Verified purchases and refunds will appear here after processing."/>}
  </ChartPanel>;
}

export function CategoryChart({snapshot, drill}: ChartProps) {
  const points = snapshot.dashboard.categories.filter(point => Number(point.amount) > 0);
  const purchases = snapshot.dashboard.coverage[0];
  return <ChartPanel title="Spending by category" caption="Verified purchases">
    {points.length ? <>
      <div className="donut-plot"><ResponsiveContainer width="100%" height="100%">
        <PieChart><Tooltip content={({active, payload}) => active ? <ExactHint point={payload?.[0]?.payload} currency={snapshot.currency}/> : null}/>
          <Pie data={coordinates(points).map((point, i) => ({...point, fill: palette[i % palette.length]}))}
            dataKey="coordinate" nameKey="label" innerRadius="66%" outerRadius="89%" paddingAngle={2} stroke="none"
            isAnimationActive={false} onClick={(_, index) => drill(points[index], "Spending by category")}/>
        </PieChart>
      </ResponsiveContainer><div className="donut-total"><strong>{currencyText(purchases.amount, snapshot.currency)}</strong><span>Purchases</span></div></div>
      <div className="chart-legend">{points.map((point, index) => <button key={point.label} onClick={() => drill(point, "Spending by category")}>
        <i style={{background: palette[index % palette.length]}}/><span className="category">{point.label}</span>
        <strong>{currencyText(point.amount, snapshot.currency, false)}</strong><ArrowUpRight size={12}/></button>)}</div>
    </> : <ChartEmpty message="Positive expenses with verified totals will appear here."/>}
  </ChartPanel>;
}

function HorizontalChart({title, caption, points, snapshot, drill, empty, detail}: ChartProps & {
  title: string; caption: string; points: Point[]; empty: string; detail?: (point: Point) => string;
}) {
  const data = coordinates(points).map(point => ({...point, fill: Number(point.amount) < 0 ? "var(--plot-refund)" :
    point.label === "Provisional" ? "var(--plot-5)" : palette[0]}));
  return <ChartPanel title={title} caption={caption}>
    {points.length ? <>
      <div className="chart-plot" style={{height: Math.max(160, 41 * points.length + 46)}}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} layout="vertical" margin={{top: 6, right: 20, bottom: 0, left: 2}}>
            <CartesianGrid horizontal={false} stroke="var(--line-light)"/>
            <XAxis type="number" tickFormatter={tickMoney} tick={axisStyle} tickLine={false} axisLine={false}/>
            <YAxis type="category" dataKey="label" width={115} tick={axisStyle} tickLine={false} axisLine={false}
              tickFormatter={value => value.length > 17 ? `${value.slice(0, 16)}…` : value}/>
            <ReferenceLine x={0} stroke="var(--line)"/>
            <Tooltip content={({active, payload}) => {
              const point = payload?.[0]?.payload as Point | undefined;
              return active ? <ExactHint point={point} currency={snapshot.currency} detail={point ? detail?.(point) : undefined}/> : null;
            }}/>
            <Bar dataKey="coordinate" barSize={18} radius={3} isAnimationActive={false} cursor="pointer"
              onClick={(_, index) => drill(points[index], title)}/>
          </BarChart>
        </ResponsiveContainer>
      </div>
      <div className="chart-foot"><PointPicker label={title} points={points} drill={drill}/></div>
    </> : <ChartEmpty message={empty}/>}
  </ChartPanel>;
}

function TaxChart({snapshot, drill}: ChartProps) {
  const tax = snapshot.dashboard.tax;
  const months = tax.months;
  const labels = [...new Set(months.flatMap(month => Object.keys(month.parts)))];
  const points = months.flatMap(month => [month, ...Object.entries(month.parts).map(([key, point]) =>
    ({...point, label: `${month.label} · ${taxLabel(key)}`}))]);
  const data = months.map(month => ({
    label: month.label,
    ...Object.fromEntries(Object.entries(month.parts).map(([key, part]) => [key, Number(part.amount)])),
  }));
  return <ChartPanel title="Tax breakdown" caption={`${tax.covered} of ${tax.eligible} verified receipts covered · ${snapshot.currency}`}>
    {months.length ? <>
      <div className="chart-plot">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} stackOffset="sign" margin={{top: 11, right: 22, bottom: 0, left: 2}}>
            <CartesianGrid vertical={false} stroke="var(--line-light)"/>
            <XAxis dataKey="label" tickFormatter={prettyDate} tick={axisStyle} tickLine={false} axisLine={false} minTickGap={15}/>
            <YAxis tickFormatter={tickMoney} tick={axisStyle} tickLine={false} axisLine={false} width={49}/>
            <ReferenceLine y={0} stroke="var(--line)"/>
            <Tooltip content={({active, label}) => {
              const point = months.find(month => month.label === label);
              return active && point ? <div className="chart-tooltip"><strong>{prettyDate(point.label)}</strong>
                {Object.entries(point.parts).map(([key, part]) => <span key={key}>{taxLabel(key)} <b>{currencyText(part.amount, snapshot.currency)}</b></span>)}
                <small>Net tax {currencyText(point.amount, snapshot.currency)}</small></div> : null;
            }}/>
            {labels.map((label, index) => <Bar key={label} dataKey={label} stackId="tax" fill={palette[index % palette.length]}
              maxBarSize={60} isAnimationActive={false} cursor="pointer" onClick={(_, row) => {
                const month = months[row];
                const part = month.parts[label];
                if (part) drill({...part, label: `${taxLabel(label)} · ${prettyDate(month.label)}`}, "Tax breakdown");
              }}/>)}
          </BarChart>
        </ResponsiveContainer>
      </div>
      <div className="chart-key">{labels.map((label, index) => <span key={label}><i style={{background: palette[index % palette.length]}}/>{taxLabel(label)}</span>)}</div>
      <div className="chart-foot"><PointPicker label="Tax breakdown" points={points.map(point => ({
        ...point, label: point.label.length === 7 ? prettyDate(point.label) : point.label,
      }))} drill={drill}/><small>{tax.confirmed > 0 ? `${tax.confirmed} user-confirmed · ` : ""}Unknown tax is omitted.</small></div>
    </> : <ChartEmpty message="Supported or user-confirmed tax appears when its receipt enters verified spending."/>}
  </ChartPanel>;
}

function SpendingCalendar({snapshot, drill}: ChartProps) {
  const [selection, setSelection] = useState("");
  const {trend, monthly} = snapshot.dashboard;
  const months = monthly.map(point => point.label);
  const month = months.includes(selection) ? selection : months.at(-1);
  const points = new Map(trend.filter(point => point.receipt_ids.length).map(point => [point.label, point]));
  const first = month ? new Date(`${month}-01T00:00:00Z`) : null;
  const days = first ? new Date(Date.UTC(first.getUTCFullYear(), first.getUTCMonth() + 1, 0)).getUTCDate() : 0;
  const offset = first ? (first.getUTCDay() + 6) % 7 : 0;
  const visiblePoints = trend.filter(point => point.label.startsWith(month ?? "") && point.receipt_ids.length);
  const max = Math.max(1, ...visiblePoints.map(point => Math.abs(Number(point.amount))));
  return <ChartPanel title="Spending calendar" caption={`Daily verified net · ${snapshot.currency}`}
    tools={month && <select aria-label="Calendar month" value={month} onChange={event => setSelection(event.target.value)}>
      {months.map(item => <option value={item} key={item}>{prettyDate(item)}</option>)}</select>}>
    {month ? <div className="calendar-wrap">
      <div className="spend-calendar">
        {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map(day => <span key={day}>{day}</span>)}
        {Array.from({length: offset}, (_, index) => <div key={`gap-${index}`}/>)}
        {Array.from({length: days}, (_, index) => {
          const date = `${month}-${String(index + 1).padStart(2, "0")}`;
          const point = points.get(date);
          const active = point ? currencyText(point.amount, snapshot.currency) : "";
          if (!point) return <div className="calendar-day" key={date}>{index + 1}</div>;
          const negative = Number(point.amount) < 0;
          const strength = 15 + 85 * Math.abs(Number(point.amount)) / max;
          const accessible = `${date} · ${active} · ${point.receipt_ids.length} receipts`;
          return <button type="button" key={date} className="calendar-day calendar-active" aria-label={accessible} title={accessible}
            onClick={() => drill(point, "Spending calendar")}>
            <span aria-hidden="true" style={{background: negative ? "var(--plot-refund)" : palette[0], opacity: strength / 100}}/>
            <span>{index + 1}</span><strong>{currencyText(point.amount, snapshot.currency, false)}</strong>
          </button>;
        })}
      </div>
      <div className="chart-key"><span><i style={{background: palette[0]}}/>Net purchases</span>
        <span><i style={{background: "var(--plot-refund)"}}/>Net refunds</span></div>
    </div> : <ChartEmpty message="Verified daily activity appears on the calendar."/>}
  </ChartPanel>;
}

export function Insights({snapshot, drill}: ChartProps) {
  const { dashboard, currency } = snapshot;
  return <div className="stack">
    <div className="analytics-grid">
      <HorizontalChart title="Top merchants" caption={`Verified purchases · ${currency}`} points={dashboard.merchants.slice(0, 7)}
        snapshot={snapshot} drill={drill} empty="Merchant rankings use verified purchases."/>
      <TaxChart snapshot={snapshot} drill={drill}/>
    </div>
    <div className="analytics-grid">
      <HorizontalChart title="Verified and provisional" caption={`Purchases, signed refunds and provisional net · ${currency}`}
        points={dashboard.coverage.filter(point => point.receipt_ids.length)} snapshot={snapshot} drill={drill}
        empty="Processed receipts with converted amounts will appear here."/>
      <HorizontalChart title="Monthly expenditure comparison" caption={`Verified net spending · Latest 12 months with activity · ${currency}`}
        points={dashboard.monthly.slice(-12).map(point => ({...point, label: prettyDate(point.label)}))}
        snapshot={snapshot} drill={drill} empty="Monthly net spending includes verified refunds."/>
    </div>
    <div className="analytics-grid"><HorizontalChart title="Currency distribution" caption={`Verified net amounts converted to ${currency}, grouped by original currency`}
      points={dashboard.currencies} snapshot={snapshot} drill={drill}
      detail={point => {
        const item = dashboard.currencies.find(candidate => candidate.label === point.label);
        return item ? `Original net ${currencyText(item.original, item.label)}` : "";
      }} empty="Receipts enter this view when historical conversion is available."/>
    <SpendingCalendar snapshot={snapshot} drill={drill}/></div>
  </div>;
}

export function ReceiptDrill({selection, snapshot, close, open}: {
  selection: {point: Point; context: string}; snapshot: Snapshot; close: () => void; open: (id: string) => void;
}) {
  const ids = new Set(selection.point.receipt_ids);
  const rows = snapshot.rows.filter(row => ids.has(row.id));
  return <Dialog title={selection.context} onClose={close} wide>
    <div className="drill-total">
      <span>{selection.point.label}</span><strong>{currencyText(selection.point.amount, snapshot.currency)}</strong>
    </div>
    <div className="activity-list chart-receipts">{rows.map(row => <button className="activity" key={row.id} onClick={() => {
      close(); open(row.id);
    }}><div><strong>{row.merchant || row.filename}</strong><small>{row.date ?? "Date unknown"}</small></div>
      <div className="drill-value"><strong>{currencyText(selection.point.contributions?.[row.id] ?? row.converted, snapshot.currency)}</strong><Status row={row}/></div>
      {row.total?.startsWith("-") ? <ArrowDownRight size={15}/> : <ArrowUpRight size={15}/>}</button>)}</div>
  </Dialog>;
}
