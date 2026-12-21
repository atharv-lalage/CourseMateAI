const API_URL = "/api";
const REFUSAL_MESSAGE = "I could not find enough information in your uploaded notes to answer this question.";

export async function request(path, options = {}) {
  const response = await fetch(`${API_URL}${path}`, {
    ...options,
    credentials: "same-origin",
    headers: { "X-CourseMate": "1", ...options.headers },
  });
  if (response.status === 401 && !path.startsWith("/auth/login")) {
    window.dispatchEvent(new Event("session-ended"));
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    const detail = Array.isArray(body.detail)
      ? body.detail.map((item) => `${item.loc?.join(".") || "request"}: ${item.msg}`).join("; ")
      : body.detail;
    throw new Error(detail || "Request failed");
  }
  return response;
}

export async function listDocuments() {
  return (await request("/documents")).json();
}

export async function listVersions(documentId) {
  return (await request(`/documents/${documentId}/versions`)).json();
}

export async function listAssets(documentId) {
  return (await request(`/documents/${documentId}/assets`)).json();
}

export function documentFileUrl(versionId) {
  return `${API_URL}/document-versions/${encodeURIComponent(versionId)}/file`;
}

export async function uploadDocument(file) {
  const body = new FormData();
  body.append("file", file);
  return (await request("/documents", { method: "POST", body })).json();
}

export async function deleteDocument(id) {
  await request(`/documents/${id}`, { method: "DELETE" });
}

export async function createConversation(documentVersionId, title = "New conversation") {
  return (
    await request("/conversations", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        document_version_id: documentVersionId,
        title,
      }),
    })
  ).json();
}

export async function listConversations(documentVersionId = null) {
  const query = documentVersionId
    ? `?document_version_id=${encodeURIComponent(documentVersionId)}`
    : "";
  return (await request(`/conversations${query}`)).json();
}

export async function getConversation(conversationId) {
  return (await request(`/conversations/${conversationId}`)).json();
}

export async function renameConversation(conversationId, title) {
  const response = await request(`/conversations/${conversationId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ title }),
  });
  return response.json();
}

export async function deleteConversation(conversationId) {
  await request(`/conversations/${conversationId}`, { method: "DELETE" });
}

export async function sendMessage(conversationId, question, onToken, mode = "tutor", onTitle) {
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), 120000);
  try {
    const response = await request(`/conversations/${conversationId}/messages`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ conversation_id: conversationId, question, mode }),
      signal: controller.signal,
    });
    const title = response.headers.get("X-Conversation-Title");
    if (title) onTitle?.(decodeURIComponent(title));
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let answer = "";
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      const token = decoder.decode(value, { stream: true });
      answer += token;
      onToken(answer);
    }

    answer += decoder.decode();
    if (answer.endsWith("AI response interrupted. Please try again.\n")) {
      throw new Error("AI response interrupted. Please try again.");
    }
    return {
      answer,
      citations: answer.trim() === REFUSAL_MESSAGE
        ? []
        : JSON.parse(response.headers.get("X-Citations") || "[]"),
      conversationId: response.headers.get("X-Conversation-Id"),
    };
  } catch (error) {
    if (error.name === "AbortError") {
      throw new Error("The AI service did not respond within 120 seconds. Please try again.");
    }
    throw error;
  } finally {
    window.clearTimeout(timeout);
  }
}

export const chat = sendMessage;

export async function generateSummary(id) {
  return (await request(`/documents/${id}/summary`, { method: "POST" })).json();
}

export async function generateFlashcards(id, count) {
  return (
    await request(`/documents/${id}/flashcards`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ count }),
    })
  ).json();
}

export async function generateQuiz(id, count) {
  return (
    await request(`/documents/${id}/quiz`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ count }),
    })
  ).json();
}

export async function scoreQuiz(id, quiz, answers) {
  return (
    await request(`/documents/${id}/quiz/score`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ quiz, answers }),
    })
  ).json();
}
