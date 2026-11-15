import { useId } from "react";
import { cn } from "@/lib/utils";

/**
 * The HealthMax assistant's avatar: an original illustration drawn for this project
 * (a doctor with brown hair, white coat and a stethoscope). It represents the AI assistant;
 * it is not a real clinician and the assistant does not give medical advice.
 */
export function DoctorAvatar({ className, title }: { className?: string; title?: string }) {
  const id = useId().replace(/:/g, "");
  return (
    <svg viewBox="0 0 64 64" className={cn("size-10", className)} role={title ? "img" : undefined} aria-hidden={title ? undefined : true} aria-label={title}>
      <defs>
        <linearGradient id={`${id}-bg`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#e8f1f6" />
          <stop offset="1" stopColor="#cfe0ea" />
        </linearGradient>
        <linearGradient id={`${id}-hair`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#7a4a2a" />
          <stop offset="1" stopColor="#5a3420" />
        </linearGradient>
        <clipPath id={`${id}-clip`}>
          <circle cx="32" cy="32" r="32" />
        </clipPath>
      </defs>
      <g clipPath={`url(#${id}-clip)`}>
        <rect width="64" height="64" fill={`url(#${id}-bg)`} />
        {/* Hair behind the shoulders */}
        <path d="M17 30 C15 18 22 9 32 9 C42 9 49 18 47 30 C48 38 47 45 44 50 L20 50 C17 45 16 38 17 30 Z" fill={`url(#${id}-hair)`} />
        {/* Scrubs and white coat */}
        <path d="M8 64 C9 53 17 47 26 46 L38 46 C47 47 55 53 56 64 Z" fill="#ffffff" />
        <path d="M26 46 L32 56 L38 46 Z" fill="#8fc3d9" />
        <path d="M26 46 L22 50 L28 60 L32 56 Z" fill="#eef3f6" />
        <path d="M38 46 L42 50 L36 60 L32 56 Z" fill="#eef3f6" />
        <path d="M32 56 L32 64" stroke="#dfe7ec" strokeWidth="0.8" />
        {/* Neck */}
        <path d="M28 40 L36 40 L37 47 C35 49 29 49 27 47 Z" fill="#f2c9ad" />
        {/* Face */}
        <ellipse cx="32" cy="29" rx="10.5" ry="12" fill="#f6d6c0" />
        {/* Fringe with a side part */}
        <path d="M21 28 C20 18 26 13 33 13 C40 13 44 18 43.5 26 C40 22 35 19 29 20 C26 22 23 25 21 28 Z" fill={`url(#${id}-hair)`} />
        {/* Eyes, brows, smile, cheeks */}
        <ellipse cx="28" cy="30" rx="1.1" ry="1.4" fill="#3b2a22" />
        <ellipse cx="36" cy="30" rx="1.1" ry="1.4" fill="#3b2a22" />
        <path d="M26.2 26.8 C27.3 26.1 28.7 26.1 29.6 26.7" stroke="#5a3420" strokeWidth="0.8" fill="none" strokeLinecap="round" />
        <path d="M34.4 26.7 C35.3 26.1 36.7 26.1 37.8 26.8" stroke="#5a3420" strokeWidth="0.8" fill="none" strokeLinecap="round" />
        <path d="M29.3 35 C30.8 36.5 33.2 36.5 34.7 35" stroke="#c0675a" strokeWidth="1" fill="none" strokeLinecap="round" />
        <circle cx="26" cy="33.5" r="1.6" fill="#f4a9a0" opacity="0.45" />
        <circle cx="38" cy="33.5" r="1.6" fill="#f4a9a0" opacity="0.45" />
        {/* Stethoscope around the neck */}
        <path d="M24 46 C23 52 26 56 30 57" stroke="#4b5563" strokeWidth="1.4" fill="none" strokeLinecap="round" />
        <path d="M40 46 C41 51 40 55 37 58" stroke="#4b5563" strokeWidth="1.4" fill="none" strokeLinecap="round" />
        <path d="M30 57 C32 58 34 58.5 37 58" stroke="#4b5563" strokeWidth="1.4" fill="none" strokeLinecap="round" />
        <circle cx="37.5" cy="59.5" r="2.4" fill="#c9d1d8" stroke="#6b7280" strokeWidth="0.8" />
        <circle cx="37.5" cy="59.5" r="1" fill="#9aa4ad" />
      </g>
    </svg>
  );
}
