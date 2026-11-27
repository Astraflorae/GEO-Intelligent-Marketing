export const ease = [0.22, 1, 0.36, 1] as const;
export const inkEase = [0.16, 1, 0.3, 1] as const;

export const rise = {
  hidden: { opacity: 0, y: 18 },
  show: { opacity: 1, y: 0, transition: { duration: 0.55, ease } },
};

export const stagger = {
  hidden: {},
  show: { transition: { staggerChildren: 0.08, delayChildren: 0.06 } },
};

export const monitorMotion = {
  hidden: { opacity: 0, x: -18, filter: "blur(8px)" },
  show: { opacity: 1, x: 0, filter: "blur(0px)", transition: { duration: 0.6, ease: inkEase } },
};

export const diagnosisMotion = {
  hidden: { opacity: 0, rotateX: -8, y: 24 },
  show: { opacity: 1, rotateX: 0, y: 0, transition: { duration: 0.7, ease: inkEase } },
};

export const qaMotion = {
  hidden: { opacity: 0, clipPath: "inset(0 40% 0 0)" },
  show: { opacity: 1, clipPath: "inset(0 0% 0 0)", transition: { duration: 0.55, ease: inkEase } },
};

export const knowledgeMotion = {
  hidden: { opacity: 0, scale: 0.96 },
  show: { opacity: 1, scale: 1, transition: { duration: 0.5, ease: inkEase } },
};

export const analyticsMotion = {
  hidden: { opacity: 0, y: 32 },
  show: { opacity: 1, y: 0, transition: { duration: 0.65, ease: inkEase } },
};

export const optimizeMotion = {
  hidden: { opacity: 0, y: 16, filter: "blur(6px)" },
  show: { opacity: 1, y: 0, filter: "blur(0px)", transition: { duration: 0.55, ease: inkEase } },
};
