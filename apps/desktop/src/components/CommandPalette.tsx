import { useEffect, useMemo, useRef, useState } from "react";
import { IconSearch } from "./Icons";
import { Badge, ModalDialog } from "./Primitives";

export interface PaletteCommand {
  id: string;
  label: string;
  category: string;
  shortcut?: string;
  keywords: string;
  run: () => void;
}

export function CommandPalette({
  open,
  commands,
  onClose,
}: {
  open: boolean;
  commands: readonly PaletteCommand[];
  onClose: () => void;
}) {
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (open) {
      setQuery("");
      setActiveIndex(0);
    }
  }, [open]);

  const filtered = useMemo(() => {
    const term = query.trim().toLowerCase();
    if (!term) return commands;
    return commands.filter(
      (cmd) =>
        cmd.label.toLowerCase().includes(term) ||
        cmd.category.toLowerCase().includes(term) ||
        cmd.keywords.toLowerCase().includes(term)
    );
  }, [commands, query]);

  useEffect(() => {
    setActiveIndex(0);
  }, [query]);

  function handleKeyDown(event: React.KeyboardEvent) {
    if (filtered.length === 0) return;
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setActiveIndex((idx) => (idx + 1) % filtered.length);
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActiveIndex((idx) => (idx - 1 + filtered.length) % filtered.length);
    } else if (event.key === "Home") {
      event.preventDefault();
      setActiveIndex(0);
    } else if (event.key === "End") {
      event.preventDefault();
      setActiveIndex(filtered.length - 1);
    } else if (event.key === "Enter") {
      event.preventDefault();
      const chosen = filtered[activeIndex];
      if (chosen) {
        chosen.run();
        onClose();
      }
    }
  }

  return (
    <ModalDialog
      open={open}
      title="Command Palette"
      onClose={onClose}
      initialFocusRef={inputRef}
    >
      <div className="field">
        <label htmlFor="palette-search" className="field-label">
          Search views, themes, and workstation commands
        </label>
        <div className="row-wrap" style={{ position: "relative" }}>
          <span style={{ position: "absolute", left: "0.75rem", display: "inline-flex" }}>
            <IconSearch />
          </span>
          <input
            ref={inputRef}
            id="palette-search"
            type="search"
            className="input"
            style={{ width: "100%", paddingLeft: "2.25rem" }}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Type a command, view, or shortcut..."
            aria-controls="palette-results"
          />
        </div>
      </div>

      <p className="field-hint" role="status" aria-live="polite">
        {filtered.length} {filtered.length === 1 ? "command" : "commands"} available
      </p>

      <ul id="palette-results" className="palette-list" role="listbox" aria-label="Commands">
        {filtered.map((cmd, idx) => (
          <li key={cmd.id} role="option" aria-selected={idx === activeIndex}>
            <button
              type="button"
              className="palette-item"
              data-active={idx === activeIndex}
              onMouseEnter={() => setActiveIndex(idx)}
              onClick={() => {
                cmd.run();
                onClose();
              }}
            >
              <span className="row-wrap">
                <Badge tone="info">{cmd.category}</Badge>
                <span>{cmd.label}</span>
              </span>
              {cmd.shortcut && <kbd className="kbd">{cmd.shortcut}</kbd>}
            </button>
          </li>
        ))}
        {filtered.length === 0 && (
          <li className="field-hint">No matching command. Press Escape to close.</li>
        )}
      </ul>
    </ModalDialog>
  );
}
