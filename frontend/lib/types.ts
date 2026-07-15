export type Role = "user" | "assistant" | "system";

export interface ChatMessage {
  role: Role;
  content: string;
  /** User-safe error message, if the request failed. */
  error?: string;
}

export interface Conversation {
  id: string;
  title: string;
  messages: ChatMessage[];
  createdAt: number;
}

export interface PromptTemplate {
  id: string;
  title: string;
  description: string;
  prompt: string;
  category: string;
}

export interface DetectionRule {
  id: string;
  name: string;
  platform: string;
  query: string;
  mitre: string[];
  description: string;
}

export interface StreamEvent {
  type: "meta" | "token" | "done" | "error";
  content: string;
}
