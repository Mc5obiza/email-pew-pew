// An empty VITE_API_BASE means the backend serves this page, as it does in Docker.
export const API_BASE =
  import.meta.env.VITE_API_BASE ??
  `${window.location.protocol}//${window.location.hostname}:8000`;

const MAX_ATTACHMENT_BYTES = 2_500_000;

export const plural = (count, word) => `${count} ${word}${count === 1 ? "" : "s"}`;

export const composeBody = ({ greeting, body, signature }) =>
  [greeting, body, signature]
    .map((part) => (part || "").trim())
    .filter(Boolean)
    .join("\n\n");

export const readJson = async (response, fallback) => {
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const error = new Error(typeof data?.detail === "string" ? data.detail : fallback);
    error.status = response.status;
    throw error;
  }
  return data;
};

const readAsBase64 = (file) =>
  new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.split(",")[1] || "");
    reader.onerror = () =>
      reject(new Error("Could not read the resume file. Choose it again in Step 1."));
    reader.readAsDataURL(file);
  });

export const checkClaims = async (resumeFile, body) => {
  const form = new FormData();
  form.append("resume_file", resumeFile);
  form.append("body", body);
  const response = await fetch(`${API_BASE}/check-email`, { method: "POST", body: form });
  return readJson(response, "Could not check the claims. Your draft is unchanged.");
};

// The server answers 409 when this contact was already emailed, unless allowDuplicate is set.
export const sendWithGmail = async ({
  recipient,
  subject,
  body,
  attachment,
  allowDuplicate = false
}) => {
  if (attachment && attachment.size > MAX_ATTACHMENT_BYTES) {
    throw new Error("Your resume is larger than 2.5 MB. Use a smaller file or don't attach it.");
  }
  const response = await fetch(`${API_BASE}/auth/gmail/send`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      recipient,
      subject,
      body,
      allow_duplicate: allowDuplicate,
      attachment: attachment
        ? { filename: attachment.name, content_base64: await readAsBase64(attachment) }
        : null
    })
  });
  return readJson(response, "Gmail could not send this message. Your draft is unchanged.");
};
