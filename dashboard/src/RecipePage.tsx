import { useParams } from "react-router";
import { paths } from "./api";
import { DiffView } from "./DiffView";
import { InstructionsText } from "./InstructionsText";
import { PageHeader } from "./PageHeader";
import { PageState } from "./PageState";
import { useApi } from "./useApi";
import { VersionOrigin } from "./VersionOrigin";

export function RecipePage() {
  const { version: number = "" } = useParams();
  const { data: recipes, error } = useApi(paths.recipes);
  const { data: change } = useApi(paths.recipeChange(number), false);
  const recipe = recipes?.find((one) => String(one.version) === number);
  return (
    <section>
      <PageHeader
        title={`Recipe version ${number}`}
        back={{ to: "/improvement", label: "Back to improvement" }}
        purpose="One version of what the improver follows in a round, and what it changed from the one before."
      />
      <PageState
        what="This recipe"
        error={recipes && !recipe ? "There is no such recipe" : error}
        loaded={recipe !== undefined}
      />
      {recipe && (
        <>
          <VersionOrigin record={recipe} />
          <section className="panel" aria-labelledby="change-heading">
            <h2 id="change-heading">What it changed</h2>
            {change === null && (
              <p>
                This is the first recipe, so there is nothing to compare it
                with.
              </p>
            )}
            {change && <DiffView change={change} what="Recipe" />}
          </section>
          <section className="panel" aria-labelledby="text-heading">
            <h2 id="text-heading">The recipe in full</h2>
            <InstructionsText text={recipe.recipe} />
          </section>
        </>
      )}
    </section>
  );
}
