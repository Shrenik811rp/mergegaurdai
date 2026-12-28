import { Fragment } from "react";

interface InlineMarkdownProps {
  text: string;
  className?: string;
}

const TOKEN_RE = /(`[^`]+`|\*\*[^*]+\*\*)/g;

export function InlineMarkdown({ text, className }: InlineMarkdownProps) {
  const parts = text.split(TOKEN_RE);

  return (
    <span className={className}>
      {parts.map((part, idx) => {
        if (part.startsWith("`") && part.endsWith("`") && part.length >= 2) {
          const token = part.slice(1, -1);
          const wrapCls = token.length > 32 ? "break-words whitespace-normal" : "whitespace-nowrap";
          return (
            <code
              key={idx}
              className={`rounded-[5px] border border-white/[0.09] bg-white/[0.07] px-1.5 py-[1px] font-mono text-[0.88em] text-[#E6EAF2] ${wrapCls}`}
            >
              {token}
            </code>
          );
        }
        if (part.startsWith("**") && part.endsWith("**") && part.length >= 4) {
          return (
            <strong key={idx} className="font-semibold text-[#F5F7FA]">
              {part.slice(2, -2)}
            </strong>
          );
        }
        return <Fragment key={idx}>{part}</Fragment>;
      })}
    </span>
  );
}
