import { useId } from "react";

type Props = {
  size?: number;
  className?: string;
  title?: string;
};

export default function AzimuthLogo({ size = 32, className = "", title = "Azimuth" }: Props) {
  const gradientId = useId().replace(/:/g, "");

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 32 32"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      role="img"
      aria-label={title}
      className={className}
    >
      <defs>
        <linearGradient id={gradientId} x1="4" y1="2" x2="28" y2="30" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#4F46E5" />
          <stop offset="1" stopColor="#3730A3" />
        </linearGradient>
      </defs>
      <rect width="32" height="32" rx="8" fill={`url(#${gradientId})`} />
      <path
        d="M22.54 6.66 A11.4 11.4 0 0 1 26.84 19.52"
        fill="none"
        stroke="#FFFFFF"
        strokeOpacity="0.38"
        strokeWidth="1.25"
        strokeLinecap="round"
      />
      <circle cx="26.84" cy="19.52" r="1.75" fill="#34D399" stroke="#FFFFFF" strokeWidth="0.6" />
      <path d="M16 5.1 L22.9 25.1 L18.15 22.55 L16 26.1 L13.85 22.55 L9.1 25.1 Z" fill="#FFFFFF" />
    </svg>
  );
}
