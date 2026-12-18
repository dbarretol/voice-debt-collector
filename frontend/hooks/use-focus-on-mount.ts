import { useEffect, useRef } from 'react';

/**
 * Lleva el foco al título de una pantalla al mostrarla. Sin esto, al cambiar de pantalla
 * el botón pulsado desaparece y el foco se pierde.
 */
export function useFocusOnMount<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  useEffect(() => {
    ref.current?.focus();
  }, []);
  return ref;
}
