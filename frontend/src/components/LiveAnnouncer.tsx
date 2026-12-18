import React, { useEffect, useRef, useState } from 'react';
import { subscribeAnnouncer } from '../a11y/announce';

const POLITE_TTL_MS = 5000;
const ASSERTIVE_TTL_MS = 10000;

export const LiveAnnouncer: React.FC = () => {
  const [polite, setPolite] = useState('');
  const [assertive, setAssertive] = useState('');
  const politeTimer = useRef<number | null>(null);
  const assertiveTimer = useRef<number | null>(null);
  const politeClearTimer = useRef<number | null>(null);
  const assertiveClearTimer = useRef<number | null>(null);

  useEffect(() => {
    const clearAll = () => {
      if (politeTimer.current) window.clearTimeout(politeTimer.current);
      if (assertiveTimer.current) window.clearTimeout(assertiveTimer.current);
      if (politeClearTimer.current) window.clearTimeout(politeClearTimer.current);
      if (assertiveClearTimer.current) window.clearTimeout(assertiveClearTimer.current);
      setPolite('');
      setAssertive('');
    };

    const unsub = subscribeAnnouncer((msg, politeness) => {
      if (politeness === 'assertive') {
        if (assertiveTimer.current) window.clearTimeout(assertiveTimer.current);
        if (assertiveClearTimer.current) window.clearTimeout(assertiveClearTimer.current);
        setAssertive('');
        assertiveTimer.current = window.setTimeout(() => {
          setAssertive(msg);
          assertiveClearTimer.current = window.setTimeout(() => setAssertive(''), ASSERTIVE_TTL_MS);
        }, 50);
      } else {
        if (politeTimer.current) window.clearTimeout(politeTimer.current);
        if (politeClearTimer.current) window.clearTimeout(politeClearTimer.current);
        setPolite('');
        politeTimer.current = window.setTimeout(() => {
          setPolite(msg);
          politeClearTimer.current = window.setTimeout(() => setPolite(''), POLITE_TTL_MS);
        }, 50);
      }
    }, clearAll);

    return () => {
      clearAll();
      unsub();
    };
  }, []);

  return (
    <>
      <div className="sr-only" aria-live="polite" aria-atomic="true" data-testid="live-polite">
        {polite}
      </div>
      <div className="sr-only" aria-live="assertive" aria-atomic="true" data-testid="live-assertive">
        {assertive}
      </div>
    </>
  );
};
