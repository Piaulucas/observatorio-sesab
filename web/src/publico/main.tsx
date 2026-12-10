import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { PainelBI } from "./bi/PainelBI";
import { registrarVisita } from "./contador";

// Entrada exclusiva do build público: painel BI aprovado. Nada de App/Central/admin.
registrarVisita(); // contador próprio e anônimo; só age no domínio de produção
createRoot(document.getElementById("raiz")!).render(
  <StrictMode>
    <PainelBI />
  </StrictMode>,
);
