/**
 * True inside the family pages, where the owner's settings and controls are out of reach.
 * Read from the address so that views also work outside a router (their tests).
 */
export const useInFamily = () => window.location.pathname.startsWith("/family");
