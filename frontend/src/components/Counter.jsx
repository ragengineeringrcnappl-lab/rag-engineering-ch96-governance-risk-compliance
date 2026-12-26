import React, { useEffect, useState } from "react";

// Count-up number. Animates from 0 to the target over ~700 ms.
export default function Counter({ value, suffix = "", decimals = 0 }) {
  const [shown, setShown] = useState(0);
  useEffect(() => {
    const target = Number(value) || 0;
    const start = performance.now();
    let frame;
    const tick = (now) => {
      const t = Math.min(1, (now - start) / 700);
      setShown(target * (1 - Math.pow(1 - t, 3)));
      if (t < 1) frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [value]);
  return <span className="counter">{shown.toFixed(decimals)}{suffix}</span>;
}
