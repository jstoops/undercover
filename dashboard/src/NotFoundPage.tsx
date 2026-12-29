import { PageHeader } from "./PageHeader";

export function NotFoundPage() {
  return (
    <section>
      <PageHeader
        title="Page not found"
        back={{ to: "/", label: "Go to the queue" }}
        purpose="There is no page here. Check the address, or pick a page from the menu."
      />
    </section>
  );
}
