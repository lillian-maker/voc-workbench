import { createContext, useContext } from 'react';

export type NavigateFn = (path: string, query?: string) => void;

export const NavigateContext = createContext<NavigateFn>((path) => {
  window.location.hash = `#${path}`;
});

export const useNavigate = (): NavigateFn => useContext(NavigateContext);
