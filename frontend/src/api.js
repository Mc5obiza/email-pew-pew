export const API_BASE =
  import.meta.env.VITE_API_BASE ||
  `${window.location.protocol}//${window.location.hostname}:8000`;

const MAX_ATTACHMENT_BYTES = 2_500_000;

export const composeBody = ({ greeting, body, signature }) =>
  [greeting, body, signature]
    .map((part) => (part || "").trim())
    .filter(Boolean)
    .join("\n\n");

export const readJson = async (response, fallback) => {
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(typeof data?.detail === "string" ? data.detail : fallback);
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

export const sendWithGmail = async ({ recipient, subject, body, attachment }) => {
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
      attachment: attachment
        ? { filename: attachment.name, content_base64: await readAsBase64(attachment) }
        : null
    })
  });
  return readJson(response, "Gmail could not send this message. Your draft is unchanged.");
};
