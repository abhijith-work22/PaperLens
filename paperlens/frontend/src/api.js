const unavailable =
  "PaperLens can't reach the local server. On Mac, open PaperLens.app and try again when the book menu says it is ready. On Windows, check the backend server.";

export async function api(path, data, method = "POST") {
  const upload = data instanceof File;
  const body = upload ? data : JSON.stringify(data);
  let response;
  try {
    response = await fetch("/api/v1/" + path, {
      method: data ? method : "GET",
      headers: {
        "X-PaperLens": "1",
        "Content-Type": upload ? "application/pdf" : "application/json",
      },
      body,
    });
  } catch {
    throw new Error(unavailable);
  }
  if (response.status === 204) return null;
  const result = await response.json().catch(() => null);
  if (!response.ok || result === null) {
    let message = "PaperLens received an unexpected response. Please try again.";
    if (typeof result?.detail === "string") message = result.detail;
    else if (response.status >= 500 && !result) message = unavailable;
    else if (response.status === 422) message = "Check the information you entered.";
    throw Object.assign(new Error(message), { status: response.status });
  }
  return result;
}
