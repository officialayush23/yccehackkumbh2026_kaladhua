import { XIcon } from "lucide-react"

/** Shows an engine-generated HTML document (district brief, investigation report) inside the app.
 *  The page has its own "Save as PDF" button; links in a desktop webview do not open new windows. */
export function DocFrame({ url, title, onClose }: { url: string; title: string; onClose: () => void }) {
  return (
    <div className="fixed inset-0 z-50 flex flex-col bg-black/40 p-6" onClick={onClose}>
      <div className="mx-auto flex h-full w-full max-w-[960px] flex-col overflow-hidden rounded-2xl bg-card" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between border-b border-line px-4 py-2">
          <span className="text-[13px] font-medium">{title}</span>
          <div className="flex items-center gap-3">
            <a href={url.replace(/\.html$/, ".md")} download className="text-[12.5px] text-ink-2 hover:text-foreground">Markdown</a>
            <button onClick={onClose} aria-label="Close"><XIcon className="size-4" /></button>
          </div>
        </div>
        <iframe src={url} title={title} className="flex-1 bg-white" />
      </div>
    </div>
  )
}
