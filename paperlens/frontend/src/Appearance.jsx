import React, { useState, useRef, useEffect } from "react";
import { Palette, Check, ChevronDown } from "lucide-react";

export const designs = {
  blue: "Cobalt",
  jade: "Lagoon",
  iris: "Iris",
  midnight: "Midnight",
  citrus: "Citrus",
  dawn: "Dawn",
  berry: "Berry",
  classic: "Classic",
};
export function Appearance({ design, choose }) {
  const [visible, toggle] = useState(false);
  const root = useRef(null);
  useEffect(() => {
    if (!visible) return;
    function outside(e) {
      if (!root.current.contains(e.target)) toggle(false);
    }
    function escape(e) {
      if (e.key === "Escape") {
        toggle(false);
        root.current.querySelector("button").focus();
      }
    }
    document.addEventListener("pointerdown", outside);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("keydown", escape);
    };
  }, [visible]);
  return (
    <div
      className="appearance"
      ref={root}
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) toggle(false);
      }}
    >
      <button
        aria-label="Dashboard styles"
        aria-expanded={visible}
        onClick={() => toggle(!visible)}
      >
        <Palette />
        <span>{designs[design]}</span>
        <ChevronDown />
      </button>
      {visible && (
        <div
          className="stylePicker box"
          role="group"
          aria-label="Choose dashboard style"
        >
          <strong>Dashboard style</strong>
          <div>
            {Object.entries(designs).map(([id, name]) => (
              <button
                key={id}
                data-design={id}
                aria-pressed={design === id}
                onClick={() => {
                  choose(id);
                  toggle(false);
                  root.current.querySelector("button").focus();
                }}
              >
                <span className="sample">
                  <i />
                  <i />
                  <i />
                </span>
                <span>
                  {name}
                  {design === id && <Check />}
                </span>
              </button>
            ))}
          </div>
          <small>
            Saved in this browser. Classic restores the original layout and
            accent.
          </small>
        </div>
      )}
    </div>
  );
}
export function PaperArt({ design }) {
  if (design === "midnight")
    return (
      <svg className="paperArt" viewBox="0 0 350 220" aria-hidden="true">
        {Array.from({ length: 22 }, (_, i) => (
          <path
            key={i}
            fill="none"
            stroke={i % 4 === 0 ? "#86fff2" : "#33cfff"}
            strokeWidth="1.3"
            opacity={0.42 + i / 40}
            d={`M-10 ${102 + i * 4} C85 ${210 - i * 6},130 ${-106 + i * 11},212 ${85 + i * 4} S306 ${170 - i * 8},365 ${12 + i * 4}`}
          />
        ))}
      </svg>
    );
  if (design === "dawn")
    return (
      <svg className="paperArt" viewBox="0 0 350 240" aria-hidden="true">
        <circle cx="190" cy="119" r="83" fill="#ffae28" />
        {["#ff8741", "#f45b37", "#ad3229", "#592333"].map((c, i) => (
          <path
            fill={c}
            key={c}
            d={`M0 ${130 + i * 24} Q80 ${72 + i * 36} 160 ${130 + i * 21} T360 ${80 + i * 38} V250H0Z`}
          />
        ))}
      </svg>
    );
  if (design === "citrus")
    return (
      <svg className="paperArt" viewBox="0 0 310 220" aria-hidden="true">
        {Array.from({ length: 13 }, (_, i) => (
          <ellipse
            key={i}
            cx="155"
            cy="110"
            rx="97"
            ry="38"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.6"
            transform={`rotate(${i * 14} 155 110)`}
          />
        ))}
        <circle cx="155" cy="110" r="22" fill="currentColor" />
      </svg>
    );
  if (design === "berry") return null;

  return (
    <svg
      className="paperArt"
      viewBox="0 0 350 240"
      fill="none"
      aria-hidden="true"
    >
      <g stroke="white" opacity=".38">
        <circle cx="187" cy="120" r="101" />
        <circle cx="187" cy="120" r="129" strokeDasharray="3 6" />
        <ellipse
          cx="187"
          cy="120"
          rx="170"
          ry="53"
          transform="rotate(-29 187 120)"
        />
      </g>
      <g transform="translate(105 25) rotate(-14 70 80)">
        <rect
          width="120"
          height="154"
          rx="10"
          fill="white"
          fillOpacity=".25"
          stroke="white"
        />
        <path d="M14 23h70M14 35h86M14 47h38" stroke="white" strokeWidth="4" />
      </g>
      <g transform="translate(141 24) rotate(11 66 86)">
        <rect width="126" height="163" rx="10" fill="white" />
        <g stroke="var(--hero)" strokeLinecap="round">
          <path d="M17 23h57" strokeWidth="7" />
          <path
            d="M17 39h88M17 49h72M17 130h87M17 141h65"
            opacity=".32"
            strokeWidth="4"
          />
          <path d="M18 109l22-23 18 9 22-26 24 10" strokeWidth="4" />
        </g>
        <g fill="var(--hero)">
          <circle cx="40" cy="86" r="5" />
          <circle cx="80" cy="69" r="5" />
        </g>
      </g>
      <g stroke="white" strokeWidth="9" strokeLinecap="round">
        <circle cx="134" cy="117" r="34" fill="var(--hero)" fillOpacity=".7" />
        <path d="M109 142l-34 34" />
      </g>
      <path
        d="M298 75l4 12 12 4-12 4-4 12-4-12-12-4 12-4zM73 35l3 9 9 3-9 3-3 9-3-9-9-3 9-3z"
        fill="white"
      />
    </svg>
  );
}
