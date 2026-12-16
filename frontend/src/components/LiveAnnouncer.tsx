import React, { useEffect, useState } from 'react';
import { subscribeAnnouncer } from '../a11y/announce';

export const LiveAnnouncer: React.FC = () => {
  const [polite, setPolite] = useState('');
  const [assertive, setAssertive] = useState('');

  useEffect(
    () =>
      subscribeAnnouncer((msg, politeness) => {
        const set = politeness === 'assertive' ? setAssertive : setPolite;
        // Clearing first makes screen readers re-read an identical consecutive message.
        set('');
        window.setTimeout(() => set(msg), 50);
      }),
    []
  );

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
