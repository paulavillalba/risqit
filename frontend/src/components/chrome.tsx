// Page chrome: each screen declares its title, one-line description and header actions with
// <PageHeader>. Inside the app shell they appear in the fixed top bar (actions are portaled
// there); rendered on their own (unit tests), the header is drawn inline.
import { createContext, useContext, useLayoutEffect, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { InfoTip } from "./InfoTip";

export interface HeaderInfo {
  title: string;
  description?: string;
  info?: string;
}

export interface Chrome {
  setHeader: (h: HeaderInfo | null) => void;
  actionsEl: HTMLElement | null;
}

export const ChromeContext = createContext<Chrome | null>(null);

/** Browser tab title: "RisQit · <page>" on every screen. */
export function pageTitle(page: string) {
  return `RisQit · ${page}`;
}

/** For screens outside the app shell (login, password reset, errors). */
export function useDocumentTitle(page: string) {
  useLayoutEffect(() => {
    document.title = pageTitle(page);
  }, [page]);
}

export function PageHeader({
  title,
  description,
  info,
  children,
}: {
  title: string;
  description?: string;
  info?: string;
  children?: ReactNode;
}) {
  const chrome = useContext(ChromeContext);
  useLayoutEffect(() => {
    document.title = pageTitle(title);
    chrome?.setHeader({ title, description, info });
  }, [chrome, title, description, info]);
  useLayoutEffect(() => () => chrome?.setHeader(null), [chrome]);
  if (chrome) {
    return chrome.actionsEl && children ? createPortal(<>{children}</>, chrome.actionsEl) : null;
  }
  return (
    <header className="page-header">
      <div>
        <h1>{title}</h1>
        {description && (
          <p className="page-desc">
            {description} {info && <InfoTip text={info} />}
          </p>
        )}
      </div>
      <div className="page-actions no-print">{children}</div>
    </header>
  );
}
