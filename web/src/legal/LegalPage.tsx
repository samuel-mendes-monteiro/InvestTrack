import { Link } from 'react-router'

// Where people write about their data (LGPD art. 41 §1: a channel the user can reach).
export const CONTACT_EMAIL = 'samuelmmendes01@gmail.com'
// Change it with every change to the text: users are told the date of the version they read.
const UPDATED = '30/11/2026'

/**
 * Privacy policy and terms of use, on one page: both are short, and one link
 * from sign-up covers both. Every statement here describes what the code does;
 * changing the code (a new provider, a new cookie, a tracker) means changing this.
 */
export function LegalPage({ backTo, backLabel }: { backTo: string; backLabel: string }) {
  const mail = <a href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>

  return (
    <div className="page guide legal">
      <p className="guide-back">
        <Link to={backTo}>← {backLabel}</Link>
      </p>

      <section className="card welcome-hero">
        <h1>Privacidade e termos de uso</h1>
        <p className="lead">
          O InvestTrack guarda só o que precisa para mostrar a sua carteira. Não vende dados, não mostra anúncios e não
          usa rastreadores.
        </p>
        <p className="muted">Última atualização: {UPDATED}</p>
      </section>

      <section className="card" aria-labelledby="privacy-title">
        <h2 id="privacy-title">Política de privacidade</h2>

        <h3>Quem cuida dos seus dados</h3>
        <p>
          O InvestTrack, um projeto pessoal de código aberto, é o controlador dos dados, nos termos da Lei Geral de
          Proteção de Dados (Lei 13.709/2018, LGPD). Para qualquer assunto sobre os seus dados, escreva para {mail}.
        </p>

        <h3>O que é guardado</h3>
        <ul>
          <li>
            <strong>Conta:</strong> seu e-mail e a data de criação. A senha nunca é guardada: só um resumo criptográfico
            (Argon2id), do qual não dá para recuperá-la, nem nós.
          </li>
          <li>
            <strong>O que você registra:</strong> operações, proventos, renda fixa e custos de bonificação, digitados ou
            importados.
          </li>
          <li>
            <strong>Extrato da B3:</strong> o arquivo é lido para extrair as operações e descartado; ele não fica guardado.
          </li>
          <li>
            <strong>Sessão:</strong> ao entrar, o navegador recebe um único cookie, necessário para manter você logado, que
            expira em 30 dias ou quando você sai. O banco guarda só um resumo dele.
          </li>
          <li>
            <strong>No seu navegador:</strong> a preferência de ocultar valores fica no próprio aparelho e não é enviada a
            nós.
          </li>
          <li>
            <strong>Endereço IP:</strong> usado na hora para limitar tentativas de login e de cadastro, sem ser gravado no
            banco. O provedor de hospedagem o registra nos logs de acesso, que são apagados após alguns dias.
          </li>
        </ul>

        <h3>Para que</h3>
        <p>
          Só para prestar o serviço que você pediu ao criar a conta (art. 7º, V da LGPD): calcular e mostrar sua carteira,
          e mandar o e-mail de redefinição de senha quando você pedir. Não há anúncios, venda de dados nem ferramentas
          de análise de navegação.
        </p>

        <h3>Com quem é compartilhado</h3>
        <p>Com os serviços que fazem o site funcionar, e só com eles:</p>
        <ul>
          <li>
            <strong>Render</strong>, que hospeda o site.
          </li>
          <li>
            <strong>Neon</strong>, que hospeda o banco de dados.
          </li>
          <li>
            <strong>Resend</strong>, que envia o e-mail de redefinição de senha (recebe seu e-mail e o link).
          </li>
        </ul>
        <p>
          As cotações vêm da brapi.dev, da B3, do Banco Central e do IBGE. Para elas vão só códigos de ativos e datas, nada
          que identifique você.
        </p>

        <h3>Transferência internacional</h3>
        <p>
          Os servidores do Render e do Neon ficam nos Estados Unidos. Seus dados são guardados lá, com a conexão sempre
          criptografada (HTTPS) e sob os contratos de proteção de dados desses provedores (art. 33 da LGPD).
        </p>

        <h3>Por quanto tempo</h3>
        <p>
          Enquanto a conta existir. Ao excluí-la, tudo o que é seu é apagado na hora. As cópias de segurança do provedor do
          banco, usadas só para recuperar falhas, são substituídas sozinhas em poucos dias.
        </p>

        <h3>Seus direitos</h3>
        <p>Pela LGPD (art. 18), você pode:</p>
        <ul>
          <li>
            <strong>ver e corrigir</strong> seus dados a qualquer momento, no próprio site;
          </li>
          <li>
            <strong>excluir</strong> a conta e tudo o que há nela, em Perfil → Excluir conta;
          </li>
          <li>
            <strong>baixar uma cópia</strong> de tudo o que você registrou, em arquivo, em Perfil → Baixar meus dados;
          </li>
          <li>
            saber com quem seus dados são compartilhados ou tirar qualquer dúvida, por {mail};
          </li>
          <li>
            reclamar à <strong>Autoridade Nacional de Proteção de Dados (ANPD)</strong>, em gov.br/anpd.
          </li>
        </ul>
      </section>

      <section className="card" aria-labelledby="terms-title">
        <h2 id="terms-title">Termos de uso</h2>
        <ul>
          <li>
            <strong>Não é recomendação de investimento.</strong> O InvestTrack organiza e calcula os dados que você informa.
            Os números são informativos e não substituem os informes da corretora, da B3 nem um contador na declaração do
            Imposto de Renda.
          </li>
          <li>
            <strong>Cotações e índices vêm de terceiros</strong> e podem atrasar, faltar ou conter erros.
          </li>
          <li>
            <strong>Sem garantia.</strong> O serviço é gratuito, oferecido como está, e pode ficar fora do ar ou mudar. O
            código é aberto, sob a licença MIT.
          </li>
          <li>
            <strong>Sua conta é sua responsabilidade:</strong> use uma senha só dela e registre apenas dados seus.
          </li>
          <li>
            <strong>Uso indevido</strong>, como tentar acessar dados de outras pessoas ou sobrecarregar o serviço, pode
            levar ao encerramento da conta.
          </li>
          <li>Valem as leis do Brasil.</li>
        </ul>
        <p className="muted">
           Dúvidas: {mail}.
        </p>
      </section>
    </div>
  )
}
