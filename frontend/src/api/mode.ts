// Demo authentication can only be enabled by an explicit local Vite dev run.
export const isDemoMode = import.meta.env.DEV && import.meta.env.VITE_ANITRACE_DEMO === '1'
