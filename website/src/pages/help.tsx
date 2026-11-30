import type {ReactNode} from 'react';
import Link from '@docusaurus/Link';
import Layout from '@theme/Layout';
import homepageStyles from './index.module.css';
import styles from './help.module.css';

function ExternalLinkIcon(): ReactNode {
  return (
    <svg
      aria-hidden="true"
      className={styles.externalIcon}
      viewBox="0 0 16 16"
      fill="none">
      <path d="M9 2h5v5M14 2 7 9" />
      <path d="M12 9v4a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1h4" />
    </svg>
  );
}

export default function HelpPage(): ReactNode {
  return (
    <Layout title="Help" description="Find CircuitGen troubleshooting, API, provider, component, netlist, CLI, and circuit example resources.">
      <main className={`${homepageStyles.main} ${styles.main}`}>
        <header className={styles.header}>
          <h1>Help</h1>
          <p>Find answers, look up references, or report an issue with CircuitGen.</p>
        </header>

        <div className={styles.columns}>
          <section className={styles.column}>
            <h2>Getting help</h2>
            <p>Having trouble installing or using CircuitGen?</p>
            <nav aria-label="Getting help">
              <ul>
                <li><Link to="/docs/getting-started#troubleshooting">Troubleshooting</Link></li>
                <li><Link to="/docs/getting-started">Getting Started</Link></li>
                <li><Link to="/docs/examples">Examples</Link></li>
              </ul>
            </nav>
          </section>

          <section className={styles.column}>
            <h2>Quick references</h2>
            <p>Look up supported features and technical details.</p>
            <nav aria-label="Quick references">
              <ul>
                <li><Link to="/docs/ai-providers#supported-providers">Supported AI Providers</Link></li>
                <li><Link to="/docs/components">Supported Components</Link></li>
                <li><Link to="/api">Python API Reference</Link></li>
              </ul>
            </nav>
          </section>

          <section className={styles.column}>
            <h2>Issues &amp; feedback</h2>
            <p>Found a bug or have a suggestion? Open an issue on GitHub.</p>
            <nav aria-label="Issues and feedback">
              <ul>
                <li>
                  <Link
                    to="https://github.com/git-ishaan-kumar/circuitgen/issues/new"
                    target="_blank"
                    rel="noopener noreferrer">
                    Report an issue <ExternalLinkIcon />
                  </Link>
                </li>
                <li>
                  <Link
                    to="https://github.com/git-ishaan-kumar/circuitgen/issues"
                    target="_blank"
                    rel="noopener noreferrer">
                    Browse existing issues <ExternalLinkIcon />
                  </Link>
                </li>
              </ul>
            </nav>
          </section>
        </div>
      </main>
    </Layout>
  );
}
