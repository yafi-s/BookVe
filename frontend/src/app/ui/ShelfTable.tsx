import { Link } from 'wouter';
import type { CSSProperties } from 'react';
import type { ShelfBook } from '../client/types';
import { clothVars } from '../lib/cloth';
import { fractionRead, STATUS_LABEL } from '../lib/progress';

export function ShelfTable({ entries }: { entries: ShelfBook[] }) {
  return (
    <div className="page">
      <table className="table">
        <caption className="sr-only">Books on your shelf</caption>
        <thead>
          <tr>
            <th scope="col">Title</th>
            <th scope="col">Status</th>
            <th scope="col">Read</th>
            <th scope="col" className="num">Pages</th>
            <th scope="col" className="num">Notes</th>
          </tr>
        </thead>
        <tbody>
          {entries.map((e) => {
            const read = fractionRead(e);
            return (
              <tr key={e.id} style={clothVars(e.book) as CSSProperties}>
                <th scope="row">
                  <Link href={`/book/${e.id}`}>{e.book.title}</Link>
                  <span className="by">{e.book.author}</span>
                </th>
                <td>{STATUS_LABEL[e.status]}</td>
                <td className="table-read">
                  <span className="meter" aria-hidden="true">
                    <span style={{ width: `${(read ?? 0) * 100}%` }} />
                  </span>
                  {read === null ? `Page ${e.pagesRead}` : `${Math.round(read * 100)}%`}
                </td>
                <td className="num">{e.book.pages ?? 'Unknown'}</td>
                <td className="num">{e.notes.length || 'None'}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
