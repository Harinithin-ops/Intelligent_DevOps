import { Records, Summary, money, value, when } from "./RecordViews";
import type { WorkspaceModel } from "./OperationsSections";

type Props = Pick<WorkspaceModel,
  | "project"
  | "id"
  | "busy"
  | "costs"
  | "post"
  | "form"
  | "estimate"
>;

export function CostsPage({
  project,
  id,
  busy,
  costs,
  post,
  form,
  estimate,
}: Props) {
  if (!project) return null;
  return (
    <>
      {estimate && (
        <Summary
          items={[
            ["Monthly estimate", money(estimate.estimated_monthly_usd), when(estimate.generated_at)],
            [
              "Possible savings",
              estimate.cpu_avg_percent == null || estimate.memory_avg_percent == null
                ? "—"
                : money(estimate.potential_savings_usd),
              "Per month",
            ],
            [
              "Average usage",
              value(estimate.cpu_avg_percent, "%") + " / " + value(estimate.memory_avg_percent, "%"),
              "CPU / memory",
            ],
          ]}
        />
      )}
      <section className="panel">
        <h3>Estimate monthly cost</h3>
        <p>
          Reference rates are $24 per vCPU and $3.50 per GB of memory per month. Vercel billing is
          separate.
        </p>
        <form
          className="inline-form"
          onSubmit={(e) =>
            form(e, async (f) => {
              await post("cost/estimate", {
                project_id: id,
                environment: project.environment,
                allocated_vcpu: Number(f.get("vcpu")),
                allocated_memory_gb: Number(f.get("ram")),
              });
              return "Estimate saved for " + project.environment + ".";
            })
          }
        >
          <label>
            Allocated vCPU
            <input type="number" name="vcpu" required min="0.001" step="any" max="128" />
          </label>
          <label>
            Allocated memory (GB)
            <input type="number" name="ram" required min="0.001" step="any" max="512" />
          </label>
          <button className="refresh-button ts-button" disabled={busy}>
            Create estimate
          </button>
        </form>
      </section>
      <Records
        title="Cost estimates"
        items={costs}
        category={(c) => c.environment}
        hint="Latest 25 · usage averages include measurements from up to 100 recent samples"
        empty="Enter your allocated capacity to create an estimate."
      >
        {(c) => (
          <>
            <div>
              <strong>
                {money(c.estimated_monthly_usd)} per month · {c.environment}
              </strong>
              {c.recommendations.map((r, i) => (
                <small key={i}>{r}</small>
              ))}
            </div>
            <time>{when(c.generated_at)}</time>
          </>
        )}
      </Records>
    </>
  );
}
