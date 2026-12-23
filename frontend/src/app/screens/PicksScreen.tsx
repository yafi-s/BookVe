import { useState } from 'react';
import { Link } from 'wouter';
import { useLibrary } from '../client/library';
import type { Medium } from '../client/types';
import { useTitle } from '../lib/hooks';
import { Picks } from '../ui/Picks';

const MEDIA: [Medium, string][] = [['all', 'For your shelf'], ['books', 'Books'], ['comics', 'Manga and manhwa']];

export function PicksScreen() {
  const { shelf } = useLibrary();
  const [medium, setMedium] = useState<Medium>('all');
  useTitle('What to read next');
  return (
    <div className="page screen">
      <h1 tabIndex={-1}>What to read next</h1>
      {shelf.length > 0 ? (
        <>
          <fieldset className="tabs picks-media">
            <legend className="sr-only">What to suggest</legend>
            {MEDIA.map(([value, label]) => (
              <label key={value}>
                <input type="radio" name="medium" checked={medium === value} onChange={() => setMedium(value)} />
                <span>{label}</span>
              </label>
            ))}
          </fieldset>
          <Picks limit={12} medium={medium} detailed />
        </>
      ) : (
        <p className="lede">
          Suggestions come from what’s on your shelf, and it’s empty. <Link href="/">Pick a few titles you’ve liked</Link> to get some.
        </p>
      )}
    </div>
  );
}
