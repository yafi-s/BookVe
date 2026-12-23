import '@fontsource-variable/archivo/wdth.css';
import '@fontsource-variable/besley/wght.css';
import './styles/base.css';
import './styles/books.css';
import './styles/screens.css';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { App } from './App';
import { client } from './client/client';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App client={client} />
  </StrictMode>,
);
