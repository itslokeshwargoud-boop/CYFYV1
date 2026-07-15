"use client";

import { motion } from "framer-motion";
import { AlertTriangle, ShieldCheck, User } from "lucide-react";
import type { ChatMessage } from "@/lib/types";
import Markdown from "./Markdown";
import CopyButton from "./CopyButton";

export default function Message({
  message,
  streaming,
}: {
  message: ChatMessage;
  streaming?: boolean;
}) {
  const isUser = message.role === "user";
  const err = message.error;
  const hasBody = !!message.content;

  return (
    <motion.div
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.18 }}
      className="group flex gap-3 px-4 py-5 md:px-8"
    >
      <div
        className={`mt-0.5 flex h-7 w-7 flex-none items-center justify-center rounded-md border ${
          isUser
            ? "border-border bg-panel-2 text-muted"
            : "border-teal/40 bg-teal/10 text-teal-bright"
        }`}
      >
        {isUser ? <User size={15} /> : <ShieldCheck size={15} />}
      </div>

      <div className="min-w-0 flex-1">
        <div className="mb-1 flex items-center gap-2">
          <span className="text-xs font-medium text-muted">
            {isUser ? "You" : "CyfyClaw"}
          </span>
          {!isUser ? (
            <span className="font-mono text-[10px] text-muted/70">
              Powered by DeepSeek-R1
            </span>
          ) : null}
          {!isUser && hasBody && !streaming ? (
            <div className="opacity-0 transition-opacity group-hover:opacity-100">
              <CopyButton text={message.content} />
            </div>
          ) : null}
        </div>

        {isUser ? (
          <div className="whitespace-pre-wrap break-words text-[0.925rem] leading-relaxed text-text">
            {message.content}
          </div>
        ) : err ? (
          <div className="flex items-start gap-2 rounded-lg border border-danger/40 bg-danger/10 px-3 py-2 text-sm text-danger">
            <AlertTriangle size={15} className="mt-0.5 flex-none" />
            <span>{err}</span>
          </div>
        ) : (
          <div className="min-w-0">
            {hasBody ? (
              <Markdown content={message.content} />
            ) : streaming ? (
              <div className="text-sm text-muted">Analyzing…</div>
            ) : null}
            {streaming ? (
              <span className="ml-0.5 inline-block h-4 w-[7px] translate-y-0.5 animate-pulse bg-teal-bright" />
            ) : null}
          </div>
        )}
      </div>
    </motion.div>
  );
}
