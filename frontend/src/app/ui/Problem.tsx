import { ClientError } from '../client/types';
import { messageOf } from '../client/library';

function advice(error: unknown): string {
  switch (error instanceof ClientError ? error.kind : null) {
    case 'offline':
      return 'Check your connection, then try again.';
    case 'unreachable':
      return 'It may be down or still starting. Your books are safe on the server. Try again in a minute.';
    case 'timeout':
      return 'It may be starting up after a quiet spell. Try again in a few seconds.';
    case 'storage':
      return 'Allow site data for this page in your browser settings, or free some space, then try again.';
    default:
      return 'Try again. If it keeps happening, the problem is on our side.';
  }
}

export function Problem({ what, error, onRetry }: { what: string; error: unknown; onRetry?: () => void }) {
  return (
    <div className="problem" role="alert">
      <p>
        <strong>{what}</strong> {messageOf(error)} {advice(error)}
      </p>
      {onRetry && (
        <button type="button" className="button" onClick={onRetry}>
          Try again
        </button>
      )}
    </div>
  );
}
