import { plural } from "../api";

const LABELS = {
  supported: "Proven",
  unsupported: "Not proven",
  unchecked: "Not checked"
};

export const countClaims = (claims) => ({
  proven: claims.filter((claim) => claim.status === "supported").length,
  toReview: claims.filter((claim) => ["unsupported", "unchecked"].includes(claim.status)).length
});

export default function ClaimList({ claims }) {
  const visible = claims.filter((claim) => claim.status !== "no_claim");
  const { proven, toReview } = countClaims(claims);

  if (!visible.length) {
    return <p className="hint">This email makes no factual claims about you.</p>;
  }

  return (
    <div className="claims">
      <p className={`claims-summary ${toReview ? "warning" : "ok"}`}>
        {toReview
          ? `${plural(toReview, "statement")} to review, ${proven} proven by your resume`
          : `${plural(proven, "claim")} checked, all proven by your resume`}
      </p>
      <ul>
        {visible.map((claim, index) => (
          <li key={index} className={`claim ${claim.status}`}>
            <span className="claim-status">{LABELS[claim.status]}</span>
            <p>{claim.sentence}</p>
            {claim.problem ? <p className="claim-problem">{claim.problem}</p> : null}
            {claim.evidence.map((line, lineIndex) => (
              <blockquote key={lineIndex}>{line}</blockquote>
            ))}
          </li>
        ))}
      </ul>
    </div>
  );
}
