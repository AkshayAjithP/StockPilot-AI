interface SpinnerProps {
  size?: number;
}

export function Spinner({ size = 18 }: SpinnerProps) {
  return (
    <span
      className="sp-spinner"
      style={{ width: size, height: size }}
      aria-hidden="true"
    />
  );
}
