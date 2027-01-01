import { configure } from "@testing-library/react";

// Views are loaded when they are opened, which can take long on a busy computer.
configure({ asyncUtilTimeout: 20_000 });
