import { Records, State, readings, value, when, words } from "./RecordViews";

import type { WorkspaceModel } from "./OperationsSections";
import { formText as text } from "./formText";

type Props = Pick<WorkspaceModel,
  | "id"
  | "busy"
  | "anomalies"
  | "predictions"
  | "answer"
  | "setAnswer"
  | "run"
  | "post"
  | "form"
  | "latest"
>;

export function IntelligencePage({
  id,
  busy,
  anomalies,
  predictions,
  answer,
  setAnswer,
  run,
  post,
  form,
  latest,
}: Props) {
  return (
    <>
      <section className="panel">
        <div className="panel-heading">
          <div>
            <h3>Latest measurement</h3>
            <p>
              {latest
                ? readings(latest)
                : "Record a measurement in Infrastructure or Live Monitoring first."}
            </p>
            {latest && (
              <p>
                {words(latest.source)} · {when(latest.recorded_at)}
              </p>
            )}
          </div>
          <div className="inline-actions">
            <button
              className="refresh-button ts-button"
              disabled={busy || !latest}
              onClick={() =>
                void run(async () => {
                  const r = await post<{ explanation: string }>("ai/analyze/latest/" + id);
                  return r.explanation;
                })
              }
            >
              Check for anomalies
            </button>
            <button
              className="refresh-button"
              disabled={busy || !latest}
              onClick={() =>
                void run(async () => {
                  const r = await post<{ generated: number }>("ai/predict/" + id);
                  return r.generated
                    ? "New forecasts · " + r.generated
                    : "No new forecast. Trends need at least four readings of a metric and a rising risk.";
                })
              }
            >
              Check trends
            </button>
          </div>
        </div>
        <p>
          Anomaly checks use a synthetic baseline until 12 comparable samples are available. Forecasts
          measure change per sample.
        </p>
      </section>
      <Records
        title="Anomaly checks"
        items={anomalies}
        category={(a) => a.status}
        hint="Latest 25"
        empty="No analysis recorded."
      >
        {(a) => (
          <>
            <div>
              <strong>{a.explanation}</strong>
              <small>
                {when(a.detected_at)} · {String(a.metrics_snapshot?.source ?? "Unverified input")} ·
                score {value(a.anomaly_score)}
              </small>
            </div>
            <State status={a.status} />
          </>
        )}
      </Records>
      <Records
        title="Risk forecasts"
        items={predictions}
        category={(p) => p.risk_level}
        hint="Latest 25 · historical estimates"
        empty="No forecasts recorded."
      >
        {(p) => (
          <>
            <div>
              <strong>{p.prediction_summary}</strong>
              <small>
                {when(p.created_at)} · {words(p.metric_name)} · {p.forecast_window}
              </small>
              <small>{p.recommended_action}</small>
            </div>
            <State status={p.risk_level} />
          </>
        )}
      </Records>
      <section className="panel">
        <form
          className="inline-form"
          onSubmit={(e) =>
            form(e, async (f) => {
              const r = await post<{ answer: string }>("ai/assistant", {
                project_id: id,
                question: text(f, "question"),
              });
              setAnswer(r.answer);
              return "Project records checked.";
            })
          }
        >
          <label>
            Ask about this project
            <input
              required
              name="question"
              minLength={3}
              maxLength={1000}
              placeholder="Which alerts are open?"
            />
          </label>
          <button disabled={busy} className="refresh-button">
            Ask assistant
          </button>
        </form>
        {answer && <pre className="assistant-pre">{answer}</pre>}
      </section>
    </>
  );
}
