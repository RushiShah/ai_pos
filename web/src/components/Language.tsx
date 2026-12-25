"use client";
import { Fragment, useEffect, useState, type ReactNode } from "react";
import { language, setLanguage } from "@/lib/i18n";
import { LANGUAGES } from "@/lib/languages";

const KEY = "language";

function apply(code: string) {
  setLanguage(code);
  document.documentElement.lang = code;
  document.documentElement.dir = code === "ar" ? "rtl" : "ltr";
}

/** Draws everything again in the chosen language. The server renders English. */
export function LanguageRoot({ children }: { children: ReactNode }) {
  const [code, setCode] = useState("en");
  useEffect(() => {
    const change = () => {
      const stored = localStorage.getItem(KEY) ?? "en";
      apply(stored);
      setCode(stored);
    };
    change();
    addEventListener("languagechange-app", change);
    return () => removeEventListener("languagechange-app", change);
  }, []);
  return <Fragment key={code}>{children}</Fragment>;
}

export function LanguagePicker() {
  return (
    <label className="row">
      <span className="sr-only">Language</span>
      <select value={language()} onChange={(e) => {
        localStorage.setItem(KEY, e.target.value);
        dispatchEvent(new Event("languagechange-app"));
      }}>
        {LANGUAGES.map(([code, name]) => <option key={code} value={code}>{name}</option>)}
      </select>
    </label>
  );
}
