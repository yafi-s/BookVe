import { Link } from 'wouter';
import type { ShelfBook } from '../client/types';
import { fractionRead, STATUS_LABEL } from '../lib/progress';
import { Cover } from './Cover';
import { Meter } from './Meter';

export function ShelfTable({ entries }: { entries: ShelfBook[] }) {
  return (
    <table className="table">
      <caption className="sr-only">Books on your shelf</caption>
      <thead>
        <tr>
          <th scope="col">Title</th>
          <th scope="col">Status</th>
          <th scope="col">Read</th>
          <th scope="col" className="num">Pages</th>
        </tr>
      </thead>
      <tbody>
        {entries.map((e) => {
          const read = fractionRead(e);
          return (
            <tr key={e.id}>
              <th scope="row">
                <Link href={`/book/${e.id}`}>
                  <Cover book={e.book} size="M" />
                  <span>
                    <span className="title">{e.book.title}</span>
                    <span className="muted">{e.book.author}</span>
                  </span>
                </Link>
              </th>
              <td>{STATUS_LABEL[e.status]}</td>
              <td className="table-read">
                <Meter read={read} />
                {read === null ? `Page ${e.pagesRead}` : `${Math.round(read * 100)}%`}
              </td>
              <td className="num">{e.book.pages ?? 'Unknown'}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
