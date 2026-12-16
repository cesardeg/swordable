import { Fragment } from 'react';

export interface FormattedTextProps {
  readonly text: string;
}

const LINE_BREAK_PATTERN = /<br\s*\/?>|\n/gi;

/**
 * Safely renders localized strings containing `<br>` or `\n` line breaks
 * as React elements without using `dangerouslySetInnerHTML`.
 */
export function FormattedText({ text }: FormattedTextProps) {
  const lines = text.split(LINE_BREAK_PATTERN);
  return (
    <>
      {lines.map((line, idx) => (
        <Fragment key={`${String(idx)}-${line}`}>
          {idx > 0 && <br />}
          {line}
        </Fragment>
      ))}
    </>
  );
}
