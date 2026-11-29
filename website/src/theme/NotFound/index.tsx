import Link from '@docusaurus/Link';
import {PageMetadata} from '@docusaurus/theme-common';
import Layout from '@theme/Layout';
import type {ReactNode} from 'react';
import styles from './styles.module.css';

export default function NotFound(): ReactNode {
  return (
    <>
      <PageMetadata title="Page Not Found" />
      <Layout>
        <main className={styles.page}>
          <div className={styles.content}>
            <p className={styles.errorCode} aria-hidden="true">404</p>
            <h1>Page Not Found</h1>
            <p className={styles.description}>
              The page you're looking for doesn't exist or may have been moved.
            </p>
            <nav className={styles.actions} aria-label="Page not found links">
              <Link className="button button--primary button--lg" to="/">
                Back to Home
              </Link>
              <Link className="button button--secondary button--lg" to="/docs/getting-started">
                Browse Docs
              </Link>
            </nav>
          </div>
        </main>
      </Layout>
    </>
  );
}
