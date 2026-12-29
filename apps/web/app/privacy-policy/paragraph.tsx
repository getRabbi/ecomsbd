/** One paragraph of a policy; an https address in it becomes a link. */
export function Paragraph({ text }: { text: string }) {
  return (
    <p>
      {text.split(/(https:\/\/[^\s()]+)/).map((part, at) =>
        at % 2 ? (
          <a key={at} href={part} rel="noopener" style={{ overflowWrap: 'anywhere' }}>
            {part}
          </a>
        ) : (
          part
        ),
      )}
    </p>
  );
}
