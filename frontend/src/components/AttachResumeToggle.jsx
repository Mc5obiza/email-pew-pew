export default function AttachResumeToggle({ resumeFile, checked, onChange }) {
  return (
    <label className="attach-toggle">
      <input
        type="checkbox"
        checked={Boolean(resumeFile) && checked}
        disabled={!resumeFile}
        onChange={(event) => onChange(event.target.checked)}
      />
      {resumeFile ? `Attach resume (${resumeFile.name})` : "Attach resume (upload it in Step 1)"}
    </label>
  );
}
