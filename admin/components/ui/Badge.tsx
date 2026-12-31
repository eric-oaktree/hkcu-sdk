type BadgeVariant = "green" | "peach" | "red" | "blue" | "mauve" | "overlay";

const variantClasses: Record<BadgeVariant, string> = {
  green: "bg-green/20 text-green",
  peach: "bg-peach/20 text-peach",
  red: "bg-red/20 text-red",
  blue: "bg-blue/20 text-blue",
  mauve: "bg-mauve/20 text-mauve",
  overlay: "bg-surface0 text-subtext1",
};

export default function Badge({
  children,
  variant = "overlay",
}: {
  children: React.ReactNode;
  variant?: BadgeVariant;
}) {
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium ${variantClasses[variant]}`}
    >
      {children}
    </span>
  );
}
