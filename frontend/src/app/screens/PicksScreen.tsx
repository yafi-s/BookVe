import { Link } from 'wouter';
import { useLibrary } from '../client/library';
import { useTitle } from '../lib/hooks';
import { Picks } from '../ui/Picks';

export function PicksScreen() {
  const { shelf } = useLibrary();
  useTitle('What to read next');
  return (
    <>
      <div className="page intro">
        <h1 tabIndex={-1}>What to read next</h1>
        {shelf.length > 0 ? (
          <p className="lede">Each suggestion stands next to the book on your shelf that led to it.</p>
        ) : (
          <p className="lede">
            Suggestions come from the books on your shelf, and it’s empty. <Link href="/">Pick a few books you’ve liked</Link> to get some.
          </p>
        )}
      </div>
      {shelf.length > 0 && <Picks limit={6} />}
    </>
  );
}
